from src.interpreter.control_flow import EvalStream
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.values import BracketKind, NIL, PlannerList, ScaleValue, T, _is_true


class Predicate(InterpreterFunction):
    signature = ArgumentSchema.subr(rest="operands")

    def __init__(self, interpreter, name, predicate, *, aliases=()):
        super().__init__(interpreter)
        self.name = name
        self.predicate = predicate
        self.aliases = aliases

    def execute(self, args: tuple) -> EvalStream:
        yield T if len(args) == 1 and self.predicate(args[0]) else NIL


def register(interp) -> None:
    predicates = {
        "ID": lambda v: isinstance(v, str),
        "NUM": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "INT": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "REAL": lambda v: isinstance(v, float),
        "SCALE": lambda v: isinstance(v, ScaleValue),
        "LISTR": lambda v: isinstance(v, PlannerList),
        "LIST": lambda v: isinstance(v, PlannerList) and v.kind == BracketKind.ROUND,
        "LISTP": lambda v: isinstance(v, PlannerList) and v.kind == BracketKind.SQUARE,
        "LISTS": lambda v: isinstance(v, PlannerList) and v.kind == BracketKind.ANGLE,
        "EMPTY": lambda v: isinstance(v, PlannerList) and not v.elements,
        "VAR": lambda v: False,
        "NOT": lambda v: not _is_true(v),
    }
    for name, predicate in predicates.items():
        interp.register(Predicate(interp, name, predicate))
    interp.register(Predicate(interp, "ATOM", lambda v: not isinstance(v, PlannerList),
                              aliases=("ATOMIC",)))
