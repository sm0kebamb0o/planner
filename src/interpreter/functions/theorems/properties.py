from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from src.interpreter.control_flow import EvalStream
from src.interpreter.database import property_list
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentMode, ArgumentSchema, Rest
from src.interpreter.functions.base import InterpreterFunction, InterpreterMatcher, MatchStream
from src.interpreter.functions.utils import as_ident
from src.interpreter.signals import PlannerFailure
from src.interpreter.theorems import Theorem
from src.interpreter.values import NIL, Value
from src.parser.ast.nodes import FormNode


if TYPE_CHECKING:
    from src.interpreter.interpreter import PlannerInterpreter


def _theorem(name: Value, fn: str, interp: PlannerInterpreter) -> Theorem:
    name = as_ident(name, float_digits=interp._float_digits)
    theorem = interp._theorems.get(name)
    if theorem is None:
        raise PlannerFailure(fn)
    return theorem


class Geth(InterpreterFunction):
    name = "GETH"
    signature = ArgumentSchema.subr("subject", optional=("property",))

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        theorem = _theorem(args[0], "GETH", interp)
        if len(args) == 1:
            yield property_list(theorem.properties)
            return
        name = as_ident(args[1], float_digits=interp._float_digits)
        yield deepcopy(theorem.properties.get(name, NIL))


class Puth(InterpreterFunction):
    name = "PUTH"
    signature = ArgumentSchema.subr("subject", "property", "value")
    permanent = False

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        fn = self.name
        theorem = _theorem(args[0], fn, interp)
        name = as_ident(args[1], float_digits=interp._float_digits)

        def put(value: Value) -> None:
            if value == NIL:
                theorem.properties.pop(name, None)
            else:
                theorem.properties[name] = deepcopy(value)

        if not self.permanent:
            old = deepcopy(theorem.properties.get(name, NIL))
            interp._trail.push_undo(lambda: put(old))
        put(args[2])
        yield args[2]


class PermanentPuth(Puth):
    name = "PPUTH"
    permanent = True


class PropertyPairs(ArgumentSchema):
    """Каждому имени свойства соответствует один образец."""

    def check_arity(self, name: str, values: tuple | list) -> None:
        if not values or len(values) % 2:
            raise PlannerRuntimeError(f"{name}: требуются пары свойство/образец")


class TheoremPropertyMatcher(InterpreterMatcher):
    name = "TEST"
    signature = PropertyPairs(rest=Rest("property_patterns", mode=ArgumentMode.RAW), early_arity=True)

    def match(self, subject: Value, raw_args: list[FormNode]) -> MatchStream:
        theorem = self.interpreter._theorems.get(subject) if isinstance(subject, str) else None
        if theorem is None:
            yield False
        else:
            yield from self.interpreter.test_properties(lambda: theorem.properties, raw_args)
