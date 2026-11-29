from contextlib import closing

from src.interpreter.control_flow import ControlRequest, EvalStream, guard_effects
from src.interpreter.env import Frame
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import Argument, ArgumentMode, ArgumentSchema, Rest
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.values import BracketKind, NIL, PlannerList
from src.parser.ast.nodes import LListNode


_ALL = object()


def _parse_mode(mode_val):
    if isinstance(mode_val, str) and mode_val == "ALL":
        return _ALL, 0, _ALL
    if isinstance(mode_val, (int, float)):
        q = int(mode_val)
        return q, q, q
    if isinstance(mode_val, PlannerList) and len(mode_val.elements) == 3:
        def _parse_one(v):
            if isinstance(v, str) and v == "ALL":
                return _ALL
            if isinstance(v, (int, float)):
                return int(v)
            raise PlannerRuntimeError(f"FIND: неверный режим {v!r}")
        q, mn, mx = [_parse_one(e) for e in mode_val.elements]
        return q, mn, mx
    raise PlannerRuntimeError(f"FIND: неверный аргумент mode {mode_val!r}")


class Find(InterpreterFunction):
    name = "FIND"
    signature = ArgumentSchema(positional=(
        Argument("mode"), Argument("variables", ArgumentMode.RAW), Argument("result", ArgumentMode.RAW),
    ), rest=Rest("body", ArgumentMode.RAW), early_arity=True)
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter

        mode, variables, result, *body = args
        q, min_, max_ = _parse_mode(mode)
        if q == 0:
            yield NIL
            return

        if not isinstance(variables, LListNode):
            raise PlannerRuntimeError("FIND: второй аргумент — список переменных")

        with closing(interp.initial_bindings(variables.elements, self.name)) as initializers:
            for item in initializers:
                if isinstance(item, ControlRequest):
                    yield item
                    continue
                names, bindings = item
                frame = Frame(declared=set(names), bindings=dict(bindings))
                yield from guard_effects(self._collect(frame, [*body, result], q, min_, max_), interp._trail)

    def _collect(self, frame, forms, limit, minimum, maximum):
        interp = self.interpreter
        values = []
        transferred = False
        with interp.env.frame_scope(frame), closing(interp.evaluate_body(forms)) as choices:
            for item in choices:
                if isinstance(item, ControlRequest):
                    transferred = True
                    yield item
                else:
                    values.append(item)
                    if limit is not _ALL and len(values) >= limit:
                        break
        if transferred and not values:
            return
        count = len(values)
        collection = PlannerList(list(reversed(values)), kind=BracketKind.ROUND)
        if (minimum is not _ALL and count < minimum) or (maximum is not _ALL and count > maximum):
            interp._last_failure = collection
            return
        yield collection


def register(interp) -> None:
    interp.register(Find(interp))
