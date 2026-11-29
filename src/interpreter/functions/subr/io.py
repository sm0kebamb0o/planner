from src.interpreter.control_flow import EvalStream
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.functions.utils import as_int
from src.interpreter.values import BracketKind, PlannerList


class Print(InterpreterFunction):
    name = "PRINT"
    signature = ArgumentSchema.subr("value")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        print(codec.repr_value(args[0], interp._float_digits))
        yield args[0]


class Mprint(InterpreterFunction):
    name = "MPRINT"
    signature = ArgumentSchema.subr(rest="values")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        print(" ".join(codec.repr_value(a, interp._float_digits) for a in args))
        yield PlannerList(elements=list(args), kind=BracketKind.ROUND)


class Digits(InterpreterFunction):
    name = "DIGITS"
    signature = ArgumentSchema.subr(rest="arguments")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        if not args:
            yield interp._float_digits
            return
        n = as_int("DIGITS", args[0], float_digits=interp._float_digits)
        if n < 0:
            raise PlannerRuntimeError("DIGITS: число цифр не может быть отрицательным")
        interp._float_digits = n
        yield n


class Eval(InterpreterFunction):
    name = "EVAL"
    signature = ArgumentSchema.subr("value")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        ast_node = codec.value_to_form(args[0])
        yield from interp.evaluate(ast_node)


def register(interp) -> None:
    interp.register(Print(interp))
    interp.register(Mprint(interp))
    interp.register(Digits(interp))
    interp.register(Eval(interp))
