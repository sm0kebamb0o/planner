from __future__ import annotations

from contextlib import closing

from src.interpreter.control_flow import ControlRequest, EvalStream, guard_effects
from src.interpreter.database import property_map
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.functions.database.utils import _assertion, _else, _options, record_properties
from src.interpreter.functions.theorems.recommendations import validate_recommendation
from src.interpreter.theorems import TheoremType
from src.interpreter.values import NIL, PlannerList


class FactMutation(InterpreterFunction):
    signature = ArgumentSchema.fsubr("assertion", optional=("option1", "option2", "option3"))
    permanent = False

    def get_arguments(self, raw_args):
        self.signature.check_arity(self.name, raw_args)
        options = _options(self.name, raw_args[1:], self.allowed_options)
        if "REC" in options:
            validate_recommendation(options["REC"])
        yield from self._arguments(raw_args[0], options)

    def _arguments(self, assertion, options):
        interp = self.interpreter
        with closing(interp.evaluate(assertion)) as facts:
            for fact in facts:
                if isinstance(fact, ControlRequest):
                    yield fact
                    continue
                value = _assertion(fact)
                with closing(interp.evaluate_arguments(options.get("WITH", ()))) as properties:
                    for items in properties:
                        if isinstance(items, ControlRequest):
                            yield items
                        else:
                            yield value, items, options


class Assert(FactMutation):
    name = "ASSERT"
    allowed_options = {"WITH", "ELSE", "REC"}

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        value, items, options = args
        properties = property_map(PlannerList(list(items)))
        db = interp.database
        entry = db.insert(value, properties)
        if entry is None:
            yield from _else(options, interp)
            return
        if not self.permanent:
            interp._trail.push_undo(lambda: db.remove(entry.id))
        if "REC" in options:
            yield from interp.fact_theorems(entry.value, options["REC"], TheoremType.ANTEC, "DRAW")
        else:
            yield entry.value


class PermanentAssert(Assert):
    name = "PASSERT"
    permanent = True


class Data(InterpreterFunction):
    name = "DATA"
    signature = ArgumentSchema.fsubr("first", rest="forms")
    with_properties = False

    def execute(self, args: tuple) -> EvalStream:
        name = self.name
        if self.with_properties and len(args) % 2:
            raise PlannerRuntimeError(f"{name}: неверное количество аргументов")
        yield from self._insert(args, NIL)

    def _insert(self, forms, last):
        if not forms:
            yield last
            return
        interp = self.interpreter
        with closing(interp.evaluate(forms[0])) as facts:
            for fact in facts:
                if isinstance(fact, ControlRequest):
                    yield fact
                    continue
                value = _assertion(fact)
                if self.with_properties:
                    with closing(interp.evaluate(forms[1])) as choices:
                        for props in choices:
                            if isinstance(props, ControlRequest):
                                yield props
                            else:
                                interp.database.insert(value, property_map(props))
                                yield from self._insert(forms[2:], props)
                else:
                    entry = interp.database.insert(value, {})
                    yield from self._insert(forms[1:], entry.value if entry is not None else NIL)


class Db(Data):
    name = "DB"
    with_properties = True


class Erase(FactMutation):
    name = "ERASE"
    allowed_options = {"TEST", "ELSE", "REC"}

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        value, _, options = args
        db = interp.database
        entry = db.find(value)
        if entry is None:
            yield from _else(options, interp)
            return
        checks = interp.test_properties(lambda: record_properties(db, entry.id), options.get("TEST", []))
        with closing(checks) as matches:
            for result in matches:
                if isinstance(result, ControlRequest):
                    yield result
                elif result:
                    yield from guard_effects(self._remove(db, entry.id, options), interp._trail)
                else:
                    yield from _else(options, interp)

    def _remove(self, db, record_id, options):
        interp = self.interpreter
        # TEST может выполнять процедуры, поэтому используем данные фактически удалённой записи.
        removed = db.remove(record_id)
        if removed is None:
            yield from _else(options, interp)
            return
        if not self.permanent:
            interp._trail.push_undo(lambda: db.restore(removed))
        if "REC" in options:
            yield from interp.fact_theorems(removed.value, options["REC"], TheoremType.ERASING, "CHANGE")
        else:
            yield removed.value


class PermanentErase(Erase):
    name = "PERASE"
    permanent = True
