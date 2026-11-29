from contextlib import closing

from src.interpreter.control_flow import ControlExhausted, ControlRequest, EvalStream, guard_effects
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.signals import PlannerFailure
from src.interpreter.values import NIL, _is_true


class Gate(InterpreterFunction):
    name = "GATE"
    signature = ArgumentSchema.fsubr(rest="body")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        if not args:
            yield NIL
            return
        transferred = False
        succeeded = False
        try:
            with closing(guard_effects(interp.evaluate_body(args), interp._trail)) as results:
                for item in results:
                    if isinstance(item, ControlRequest):
                        transferred = True
                        yield item
                    else:
                        succeeded = True
                        mark = interp._trail.mark()
                        yield item
                        interp._trail.undo_to(mark)
        except PlannerFailure as f:
            if isinstance(f, ControlExhausted) or f.target is not None:
                raise
            interp._last_failure = f.message if f.message is not None else NIL
        if transferred and not succeeded:
            raise ControlExhausted()
        mark = interp._trail.mark()
        yield NIL
        interp._trail.undo_to(mark)


class Unfalse(InterpreterFunction):
    name = "UNFALSE"
    signature = ArgumentSchema.fsubr(rest="body")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        with closing(interp.evaluate_body(args)) as choices:
            for item in choices:
                if isinstance(item, ControlRequest) or _is_true(item):
                    yield item
                else:
                    interp._last_failure = NIL


def register(interp) -> None:
    interp.register(Gate(interp))
    interp.register(Unfalse(interp))
