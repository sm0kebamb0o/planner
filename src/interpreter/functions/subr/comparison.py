import operator

from src.interpreter.control_flow import EvalStream
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.functions.utils import as_number
from src.interpreter.values import NIL, T


class Comparison(InterpreterFunction):
    signature = ArgumentSchema.subr(rest="operands")

    def __init__(self, interpreter, name, operation, *, numeric=False):
        super().__init__(interpreter)
        self.name = name
        self.operation = operation
        self.numeric = numeric

    def execute(self, args: tuple) -> EvalStream:
        if len(args) != 2:
            yield NIL
            return
        left, right = args
        if self.numeric:
            digits = self.interpreter._float_digits
            left = as_number(self.name, left, float_digits=digits)
            right = as_number(self.name, right, float_digits=digits)
        yield T if self.operation(left, right) else NIL


def register(interp) -> None:
    for name, operation in (("EQ", operator.eq), ("NEQ", operator.ne)):
        interp.register(Comparison(interp, name, operation))
    for name, operation in (("LT", operator.lt), ("LE", operator.le),
                            ("GT", operator.gt), ("GE", operator.ge)):
        interp.register(Comparison(interp, name, operation, numeric=True))
