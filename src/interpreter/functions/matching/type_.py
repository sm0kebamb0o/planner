from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterMatcher, MatchStream
from src.interpreter.values import BracketKind, PlannerList, ScaleValue


class TypeMatcher(InterpreterMatcher):
    signature = ArgumentSchema.fsubr(rest="patterns")

    def __init__(self, interpreter, name, predicate, match_length, aliases):
        super().__init__(interpreter)
        self.name = name
        self.aliases = aliases
        self.predicate = predicate
        self.match_length = match_length

    def match(self, subject, raw_args) -> MatchStream:
        if not self.predicate(subject):
            yield False
        elif self.match_length and raw_args:
            yield from self.interpreter.match_results(raw_args[0], len(subject.elements))
        else:
            yield True


def register(interp) -> None:
    def add(name, predicate, match_length=False, aliases=()):
        interp.register(TypeMatcher(interp, name, predicate, match_length, aliases))

    add("ID",     lambda e: isinstance(e, str))
    add("NUM",    lambda e: isinstance(e, (int, float)))
    add("INT",    lambda e: isinstance(e, int))
    add("REAL",   lambda e: isinstance(e, float))
    add("SCALE",  lambda e: isinstance(e, ScaleValue))
    add("ATOM",   lambda e: not isinstance(e, PlannerList), aliases=("ATOMIC",))

    add("LIST",  lambda e: isinstance(e, PlannerList) and e.kind == BracketKind.ROUND, True)
    add("LISTP", lambda e: isinstance(e, PlannerList) and e.kind == BracketKind.SQUARE, True)
    add("LISTS", lambda e: isinstance(e, PlannerList) and e.kind == BracketKind.ANGLE, True)
    add("LISTR", lambda e: isinstance(e, PlannerList), True)

    def _var_ref_check(prefix: str):
        def check(expr) -> bool:
            return (
                isinstance(expr, PlannerList) and
                expr.kind == BracketKind.ROUND and
                len(expr.elements) == 1 and
                isinstance(expr.elements[0], str) and
                expr.elements[0].startswith(prefix) and
                len(expr.elements[0]) > len(prefix)
            )
        return check

    _vdot = _var_ref_check(".")
    _vstar = _var_ref_check("*")
    _vcol = _var_ref_check(":")
    _vsdot = _var_ref_check("!.")
    _vsstr = _var_ref_check("!*")
    _vscol = _var_ref_check("!:")

    add("VAR.",  _vdot)
    add("VAR*",  _vstar)
    add("VAR:",  _vcol)
    add("VAR!.", _vsdot)
    add("VAR!*", _vsstr)
    add("VAR!:", _vscol)
    add("VARP",  lambda e: _vdot(e) or _vstar(e) or _vcol(e))
    add("VARS",  lambda e: _vsdot(e) or _vsstr(e) or _vscol(e))
    add("VAR",   lambda e: _vdot(e) or _vstar(e) or _vcol(e) or _vsdot(e) or _vsstr(e) or _vscol(e))
