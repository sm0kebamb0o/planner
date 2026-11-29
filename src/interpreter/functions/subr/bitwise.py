from src.interpreter.control_flow import EvalStream
from src.interpreter.functions.arguments import Argument, ArgumentSchema, integer, scale
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.values import ScaleValue


class Bitor(InterpreterFunction):
    name = "BITOR"
    signature = ArgumentSchema.subr("left", "right", validator=scale)

    def execute(self, args: tuple) -> EvalStream:
        s1, s2 = args
        bits = s1.bits | s2.bits
        yield ScaleValue(bits=bits, source=oct(bits)[2:])


class Bitand(InterpreterFunction):
    name = "BITAND"
    signature = ArgumentSchema.subr("left", "right", validator=scale)

    def execute(self, args: tuple) -> EvalStream:
        s1, s2 = args
        bits = s1.bits & s2.bits
        yield ScaleValue(bits=bits, source=oct(bits)[2:])


class Comp(InterpreterFunction):
    name = "COMP"
    signature = ArgumentSchema.subr("left", "right", validator=scale)

    def execute(self, args: tuple) -> EvalStream:
        s1, s2 = args
        bits = s1.bits ^ s2.bits
        yield ScaleValue(bits=bits, source=oct(bits)[2:])


class Shift(InterpreterFunction):
    name = "SHIFT"
    signature = ArgumentSchema(positional=(
        Argument("scale", validator=scale), Argument("distance", validator=integer),
    ))

    def execute(self, args: tuple) -> EvalStream:
        s, n = args
        bits = (s.bits >> n) if n >= 0 else (s.bits << (-n))
        yield ScaleValue(bits=bits, source=oct(bits)[2:])


class Bsum(InterpreterFunction):
    name = "BSUM"
    signature = ArgumentSchema.subr("scale", validator=scale)

    def execute(self, args: tuple) -> EvalStream:
        yield args[0].bits.bit_count()


class Topbit(InterpreterFunction):
    name = "TOPBIT"
    signature = ArgumentSchema.subr("scale", validator=scale)

    def execute(self, args: tuple) -> EvalStream:
        yield args[0].bits.bit_length()


def register(interp) -> None:
    interp.register(Bitor(interp))
    interp.register(Bitand(interp))
    interp.register(Comp(interp))
    interp.register(Shift(interp))
    interp.register(Bsum(interp))
    interp.register(Topbit(interp))
