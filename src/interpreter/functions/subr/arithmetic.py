import math
import random

from src.interpreter.control_flow import EvalStream
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema, Rest, number
from src.interpreter.functions.base import InterpreterFunction


class Add(InterpreterFunction):
    name = "+"
    signature = ArgumentSchema(rest=Rest("numbers", validator=number, minimum=1))

    def execute(self, args: tuple) -> EvalStream:
        total: int | float = 0
        for value in args:
            total += value
        yield total


class Subtract(InterpreterFunction):
    name = "-"
    signature = ArgumentSchema.subr("left", "right", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        yield args[0] - args[1]


class Multiply(InterpreterFunction):
    name = "×"
    aliases = ("*",)
    signature = ArgumentSchema.subr("number", rest="numbers", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        yield math.prod(args)


class Divide(InterpreterFunction):
    name = "/"
    signature = ArgumentSchema.subr("dividend", "divisor", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        dividend, divisor = args
        if divisor == 0:
            raise PlannerRuntimeError("/: деление на ноль")
        yield float(dividend) / float(divisor)


class Div(InterpreterFunction):
    name = "DIV"
    signature = ArgumentSchema.subr("dividend", "divisor", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        n1, n2 = args
        if n2 == 0:
            raise PlannerRuntimeError("DIV: деление на ноль")
        yield int(math.floor(n1 / n2))


class Mod(InterpreterFunction):
    name = "MOD"
    signature = ArgumentSchema.subr("dividend", "divisor", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        n1, n2 = args
        if n2 == 0:
            raise PlannerRuntimeError("MOD: деление на ноль")
        yield n1 - n2 * math.floor(n1 / n2)


class Power(InterpreterFunction):
    name = "↑"
    signature = ArgumentSchema.subr("base", "exponent", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        base, exp = args
        result = base ** exp
        if isinstance(base, int) and isinstance(exp, int) and exp >= 0:
            yield int(result)
            return
        yield float(result)


class Abs(InterpreterFunction):
    name = "ABS"
    signature = ArgumentSchema.subr("number", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        yield abs(args[0])


class Entier(InterpreterFunction):
    name = "ENTIER"
    signature = ArgumentSchema.subr("number", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        yield int(math.floor(args[0]))


class Round(InterpreterFunction):
    name = "ROUND"
    signature = ArgumentSchema.subr("number", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        yield int(math.floor(args[0] + 0.5))


class Sign(InterpreterFunction):
    name = "SIGN"
    signature = ArgumentSchema.subr("number", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        x = args[0]
        yield 1 if x > 0 else (0 if x == 0 else -1)


class Sqrt(InterpreterFunction):
    name = "SQRT"
    signature = ArgumentSchema.subr("number", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        yield math.sqrt(float(args[0]))


class Max(InterpreterFunction):
    name = "MAX"
    signature = ArgumentSchema.subr("number", rest="numbers", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        yield max(args)


class Min(InterpreterFunction):
    name = "MIN"
    signature = ArgumentSchema.subr("number", rest="numbers", validator=number)

    def execute(self, args: tuple) -> EvalStream:
        yield min(args)


class Random(InterpreterFunction):
    name = "RANDOM"
    signature = ArgumentSchema.subr(rest="arguments")

    def execute(self, args: tuple) -> EvalStream:
        yield random.random()


def register(interp) -> None:
    interp.register(Add(interp))
    interp.register(Subtract(interp))
    interp.register(Multiply(interp))
    interp.register(Divide(interp))
    interp.register(Div(interp))
    interp.register(Mod(interp))
    interp.register(Power(interp))
    interp.register(Abs(interp))
    interp.register(Entier(interp))
    interp.register(Round(interp))
    interp.register(Sign(interp))
    interp.register(Sqrt(interp))
    interp.register(Max(interp))
    interp.register(Min(interp))
    interp.register(Random(interp))
