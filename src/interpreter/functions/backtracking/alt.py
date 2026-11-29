from contextlib import closing

from src.interpreter.control_flow import ControlRequest, EvalStream, guard_effects
from src.interpreter.functions.arguments import Argument, ArgumentMode, ArgumentSchema, Rest
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.signals import PlannerFailure
from src.interpreter.values import NIL


def _alternatives(forms, interp, target=None) -> EvalStream:
    for expr in forms:
        try:
            with closing(guard_effects(interp.evaluate(expr), interp._trail)) as choices:
                for item in choices:
                    if isinstance(item, ControlRequest):
                        yield item
                    else:
                        # Префикс вложенной формы принадлежит её генератору.
                        mark = interp._trail.mark()
                        yield item
                        interp._trail.undo_to(mark)
        except PlannerFailure as f:
            if f.target is not None and f.target != target:
                raise
            interp._last_failure = f.message if f.message is not None else NIL


class Alt(InterpreterFunction):
    name = "ALT"
    signature = ArgumentSchema.fsubr(rest="alternatives")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        yield from _alternatives(args, interp)


class Fp(InterpreterFunction):
    name = "FP"
    signature = ArgumentSchema(positional=(Argument("name"),),
                               rest=Rest("alternatives", ArgumentMode.RAW), early_arity=True)
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        yield from _alternatives(args[1:], self.interpreter, target=str(args[0]))


def register(interp) -> None:
    interp.register(Alt(interp))
    interp.register(Fp(interp))
