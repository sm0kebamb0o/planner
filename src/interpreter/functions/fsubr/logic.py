from contextlib import closing

from src.interpreter.control_flow import ControlRequest, EvalStream
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.values import NIL, T, _is_true


class Or(InterpreterFunction):
    name = "OR"
    signature = ArgumentSchema.fsubr(rest="forms")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        if not args:
            yield NIL
            return

        with closing(self.interpreter.evaluate(args[0])) as choices:
            for item in choices:
                if isinstance(item, ControlRequest) or _is_true(item):
                    yield item
                else:
                    yield from self.execute(args[1:])


class And(InterpreterFunction):
    name = "AND"
    signature = ArgumentSchema.fsubr(rest="forms")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        if not args:
            yield T
            return

        with closing(self.interpreter.evaluate(args[0])) as choices:
            for item in choices:
                if isinstance(item, ControlRequest):
                    yield item
                elif not _is_true(item):
                    yield NIL
                elif len(args) == 1:
                    yield item
                else:
                    yield from self.execute(args[1:])


def register(interp) -> None:
    interp.register(Or(interp))
    interp.register(And(interp))
