from src.interpreter.control_flow import EvalStream
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import Argument, ArgumentSchema, identifier
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.values import NIL, PlannerList, T


class PermanentSet(InterpreterFunction):
    name = "PSET"
    signature = ArgumentSchema(positional=(Argument("name", validator=identifier), Argument("value")))

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        name, val = args
        interp.env.set_local(name, val)
        yield val


class PermanentAdd1(InterpreterFunction):
    name = "PADD1"
    signature = ArgumentSchema.subr("name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        name = args[0]
        val = interp.env.get_local(name)
        if isinstance(val, int):
            new_val = val + 1
        elif isinstance(val, float):
            new_val = val + 1.0
        else:
            raise PlannerRuntimeError("PADD1: переменная должна быть числом")
        interp.env.set_local(name, new_val)
        yield new_val


class PermanentSub1(InterpreterFunction):
    name = "PSUB1"
    signature = ArgumentSchema.subr("name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        name = args[0]
        val = interp.env.get_local(name)
        if isinstance(val, int):
            new_val = val - 1
        elif isinstance(val, float):
            new_val = val - 1.0
        else:
            raise PlannerRuntimeError("PSUB1: переменная должна быть числом")
        interp.env.set_local(name, new_val)
        yield new_val


class PermanentFin(InterpreterFunction):
    name = "PFIN"
    signature = ArgumentSchema.subr("element_name", "list_name", validator=identifier)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        i1, i2 = args
        lst = interp.env.get_local(i2)
        if isinstance(lst, PlannerList) and lst.elements:
            interp.env.set_local(i1, lst.elements[0])
            interp.env.set_local(i2, PlannerList(elements=lst.elements[1:], kind=lst.kind))
            yield NIL
            return
        yield T


class PermanentCset(InterpreterFunction):
    name = "PCSET"
    signature = ArgumentSchema(positional=(Argument("name", validator=identifier), Argument("value")))

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        interp.env.set_constant(args[0], args[1])
        yield args[1]


def register(interp) -> None:
    interp.register(PermanentSet(interp))
    interp.register(PermanentAdd1(interp))
    interp.register(PermanentSub1(interp))
    interp.register(PermanentFin(interp))
    interp.register(PermanentCset(interp))
