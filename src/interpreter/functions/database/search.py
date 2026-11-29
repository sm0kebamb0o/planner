from __future__ import annotations

from contextlib import closing
from functools import lru_cache

from src.interpreter.control_flow import ControlExhausted, ControlRequest, EvalStream, guard_effects
from src.interpreter.database import property_list
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.functions.arguments import Argument, ArgumentMode, ArgumentSchema
from src.interpreter.functions.base import ArgumentStream, EffectPolicy, InterpreterFunction
from src.interpreter.functions.database.utils import _options, record_properties
from src.interpreter.functions.matching.core import _is_segmented
from src.interpreter.signals import PlannerFailure
from src.interpreter.values import BracketKind, PlannerList
from src.parser.ast.nodes import FloatNode, FormNode, IdentNode, IntNode, LListNode, ScaleNode


class Search(InterpreterFunction):
    name = "SEARCH"
    signature = ArgumentSchema(positional=(
        Argument("pattern", mode=ArgumentMode.RAW),
        Argument("test", mode=ArgumentMode.RAW, optional=True),
    ), early_arity=True)
    effects = EffectPolicy.CUSTOM
    first_only = False

    def get_arguments(self, raw_args: list[FormNode]) -> ArgumentStream:
        gen = super().get_arguments(raw_args)
        try:
            for args in gen:
                if isinstance(args, ControlRequest):
                    yield args
                    continue
                options = _options(self.name, args[1:], {"TEST"})
                pattern = self.interpreter.resolve_pattern(args[0])
                yield pattern, options.get("TEST", [])
        finally:
            gen.close()

    def execute(self, args: tuple) -> EvalStream:
        pattern, tests = args
        yield from self.interpreter.search(pattern, tests, first_only=self.first_only)


class Search1(Search):
    name = "SEARCH1"
    first_only = True


def search_records(pattern, tests, interp, first_only=False):
    name = "SEARCH1" if first_only else "SEARCH"
    db = interp.database
    ids = db.ids()
    transferred = found = False

    for record_id in ids:
        entry = db.get(record_id)
        if entry is None:
            continue
        mark = interp._trail.mark()
        try:
            stream = _record_matches(pattern, tests, entry, db, interp)
            with closing(guard_effects(stream, interp._trail)) as choices:
                for item in choices:
                    if isinstance(item, ControlRequest):
                        transferred = True
                        yield item
                    else:
                        found = True
                        yield item
                        if first_only:
                            break
        except PlannerFailure as failure:
            if isinstance(failure, ControlExhausted) or failure.target is not None:
                raise
        if first_only and found:
            # Закрытие приняло первый результат. Возобновление поиска его отменяет.
            interp._trail.undo_to(mark)
            break
    if transferred and not found:
        raise ControlExhausted()
    interp._last_failure = name


def _record_matches(pattern, tests, entry, db, interp):
    with closing(interp.match_results(pattern, entry.value)) as matches:
        for item in matches:
            if isinstance(item, ControlRequest):
                yield item
            elif item:
                checks = interp.test_properties(lambda: record_properties(db, entry.id), tests)
                with closing(checks) as properties:
                    for result in properties:
                        if isinstance(result, ControlRequest):
                            yield result
                        elif result:
                            current = db.get(entry.id)
                            if current is not None:
                                yield current.value


def _partial(pattern, value):
    pats = pattern.elements
    items = value.elements

    def compatible(pat, item):
        if isinstance(pat, (IdentNode, IntNode, FloatNode, ScaleNode)):
            return codec.ast_to_value(pat) == item
        if isinstance(pat, LListNode):
            return (isinstance(item, PlannerList) and item.kind == BracketKind.ROUND
                    and (any(_is_segmented(p) for p in pat.elements)
                         or len(pat.elements) == len(item.elements)))
        return True

    @lru_cache(None)
    def walk(pi, ii):
        if pi == len(pats):
            return ii == len(items)
        if _is_segmented(pats[pi]):
            return any(walk(pi + 1, j) for j in range(ii, len(items) + 1))
        return (ii < len(items) and compatible(pats[pi], items[ii])
                and walk(pi + 1, ii + 1))

    return walk(0, 0)


class Candidates(InterpreterFunction):
    name = "CANDIDATES"
    signature = ArgumentSchema(positional=(
        Argument("pattern", ArgumentMode.RAW), Argument("kind", optional=True),
    ), early_arity=True)
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        if len(args) == 2 and args[1] != "ASSERT":
            raise PlannerRuntimeError("CANDIDATES: пока поддерживается только тип ASSERT")
        pattern = interp.resolve_pattern(args[0])
        elements = []
        for record_id in interp.database.ids():
            entry = interp.database.get(record_id)
            if entry is not None and _partial(pattern, entry.value):
                elements.extend([entry.value, property_list(entry.properties)])
        yield PlannerList(elements)
