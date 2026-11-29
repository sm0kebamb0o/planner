from src.interpreter.control_flow import EvalStream
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.values import NIL


class Fail(InterpreterFunction):
    name = "FAIL"
    signature = ArgumentSchema.subr(rest="arguments")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        msg = args[0] if len(args) >= 1 else NIL
        target = str(args[1]) if len(args) >= 2 else None
        yield interp.fail(msg, target)


class Mess(InterpreterFunction):
    name = "MESS"
    signature = ArgumentSchema.subr(rest="arguments")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        yield interp._last_failure


def register(interp) -> None:
    interp.register(Fail(interp))
    interp.register(Mess(interp))
