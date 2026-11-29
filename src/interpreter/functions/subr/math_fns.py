import math

from src.interpreter.control_flow import EvalStream
from src.interpreter.functions.arguments import ArgumentSchema, number
from src.interpreter.functions.base import InterpreterFunction


class MathFunction(InterpreterFunction):
    signature = ArgumentSchema.subr("number", validator=number)

    def __init__(self, interpreter, name, operation):
        super().__init__(interpreter)
        self.name = name
        self.operation = operation

    def execute(self, args: tuple) -> EvalStream:
        yield self.operation(float(args[0]))


def register(interp) -> None:
    operations = {
        "SIN": math.sin, "COS": math.cos, "TG": math.tan, "CTG": lambda x: 1.0 / math.tan(x),
        "ARCSIN": math.asin, "ARCCOS": math.acos, "ARCTG": math.atan,
        "EXP": math.exp, "LN": math.log,
    }
    for name, operation in operations.items():
        interp.register(MathFunction(interp, name, operation))
