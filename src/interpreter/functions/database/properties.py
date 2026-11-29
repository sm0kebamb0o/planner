from __future__ import annotations

from copy import deepcopy

from src.interpreter.control_flow import EvalStream
from src.interpreter.database import property_list
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.functions.database.utils import _assertion
from src.interpreter.functions.utils import as_ident
from src.interpreter.signals import PlannerFailure
from src.interpreter.values import NIL


class Geta(InterpreterFunction):
    name = "GETA"
    signature = ArgumentSchema.subr("subject", optional=("property",))

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        value = _assertion(args[0])
        name = as_ident(args[1], float_digits=interp._float_digits) if len(args) == 2 else None
        entry = interp.database.find(value)
        if entry is None:
            raise PlannerFailure("GETA")
        yield property_list(entry.properties) if name is None else deepcopy(entry.properties.get(name, NIL))


class Puta(InterpreterFunction):
    name = "PUTA"
    signature = ArgumentSchema.subr("subject", "property", "value")
    permanent = False

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        fn = self.name
        value = _assertion(args[0])
        name = as_ident(args[1], float_digits=interp._float_digits)
        db = interp.database
        entry = db.find(value)
        if entry is None:
            raise PlannerFailure(fn)
        if not self.permanent:
            old = deepcopy(entry.properties.get(name, NIL))
            interp._trail.push_undo(lambda: db.set_property(entry.id, name, old))
        db.set_property(entry.id, name, args[2])
        yield args[2]


class PermanentPuta(Puta):
    name = "PPUTA"
    permanent = True
