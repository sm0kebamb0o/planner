from __future__ import annotations

from src.interpreter.control_flow import EvalStream
from src.interpreter.database import property_list
from src.interpreter.functions import codec
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction


class Dump(InterpreterFunction):
    name = "DUMP"
    signature = ArgumentSchema.subr()

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        entries = [interp.database.get(record_id) for record_id in interp.database.ids()]
        entries.sort(key=lambda entry: len(entry.value.elements))
        for entry in entries:
            print(codec.repr_value(entry.value, interp._float_digits),
                  codec.repr_value(property_list(entry.properties), interp._float_digits))
        yield len(entries)
