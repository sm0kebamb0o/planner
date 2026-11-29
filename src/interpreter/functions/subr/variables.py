from src.interpreter.control_flow import EvalStream
from src.interpreter.functions.arguments import Argument, ArgumentSchema, identifier
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.functions.utils import as_number
from src.interpreter.values import NIL, T


class Set(InterpreterFunction):
    name = "SET"
    signature = ArgumentSchema(positional=(
        Argument("name", validator=identifier),
        Argument("value"),
    ))

    def execute(self, args: tuple) -> EvalStream:
        name, value = args
        yield from self.interpreter.assign_local(name, value)


class Cset(InterpreterFunction):
    name = "CSET"
    signature = Set.signature

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        interp._record_undo_constant(args[0])
        interp.env.set_constant(args[0], args[1])
        yield args[1]


class Add1(InterpreterFunction):
    name = "ADD1"
    signature = ArgumentSchema.subr("name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        name = args[0]
        val = interp.env.get_local(name)
        new_val = as_number("ADD1", val, float_digits=interp._float_digits) + 1
        yield from interp.assign_local(name, new_val)


class Sub1(InterpreterFunction):
    name = "SUB1"
    signature = ArgumentSchema.subr("name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        name = args[0]
        val = interp.env.get_local(name)
        new_val = as_number("SUB1", val, float_digits=interp._float_digits) - 1
        yield from interp.assign_local(name, new_val)


class Bound(InterpreterFunction):
    name = "BOUND"
    signature = ArgumentSchema.subr("name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        yield T if interp.env.is_bound(args[0]) else NIL


class Hasval(InterpreterFunction):
    name = "HASVAL"
    signature = ArgumentSchema.subr("name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        yield T if interp.env.has_value(args[0]) else NIL


class Unassign(InterpreterFunction):
    name = "UNASSIGN"
    signature = ArgumentSchema.subr("name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        interp.env.unassign(args[0])
        yield args[0]


class VariableValue(InterpreterFunction):
    name = "VALUE"
    signature = ArgumentSchema.subr("name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        yield interp.env.get_local(args[0])


def register(interp) -> None:
    interp.register(Set(interp))
    interp.register(Cset(interp))
    interp.register(Add1(interp))
    interp.register(Sub1(interp))
    interp.register(Bound(interp))
    interp.register(Hasval(interp))
    interp.register(Unassign(interp))
    interp.register(VariableValue(interp))
