from __future__ import annotations

from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.functions.arguments import Argument, ArgumentMode, ArgumentSchema, Rest
from src.interpreter.functions.base import InterpreterMatcher, MatchStream
from src.interpreter.functions.matching.core import match_pairs
from src.interpreter.values import PlannerList, _is_true


class BeMatcher(InterpreterMatcher):
    name = "BE"
    signature = ArgumentSchema(positional=(Argument("condition"),),
                               rest=Rest("patterns", ArgumentMode.RAW), early_arity=True)

    def match(self, expr, args) -> MatchStream:
        yield _is_true(args[0])


class PatMatcher(InterpreterMatcher):
    name = "PAT"
    signature = ArgumentSchema(positional=(Argument("expression"),),
                               rest=Rest("patterns", ArgumentMode.RAW), early_arity=True)

    def match(self, expr, args) -> MatchStream:
        interp = self.interpreter
        yield from interp.match_results(codec.value_to_form(args[0]), expr)


class OneOfMatcher(InterpreterMatcher):
    name = "ONE-OF"
    signature = ArgumentSchema(positional=(Argument("list"),),
                               rest=Rest("patterns", ArgumentMode.RAW), early_arity=True)

    def match(self, expr, args) -> MatchStream:
        lst = args[0]
        if not isinstance(lst, PlannerList):
            raise PlannerRuntimeError("ONE-OF: аргумент должен быть списком")
        yield expr in lst.elements


class LinearMatcher(InterpreterMatcher):
    name = "LINEAR"
    signature = ArgumentSchema.fsubr(rest="patterns")

    def match(self, expr, args) -> MatchStream:
        interp = self.interpreter
        if not isinstance(expr, PlannerList):
            yield False
        else:
            yield from interp.match_list(args, expr.elements)


class StarMatcher(InterpreterMatcher):
    name = "STAR"
    signature = ArgumentSchema.fsubr(rest="patterns")

    def match(self, expr, args) -> MatchStream:
        interp = self.interpreter
        if not isinstance(expr, PlannerList) or not args:
            yield False
        else:
            yield from match_pairs([args[0]] * len(expr.elements), expr.elements, interp)


def register(interp) -> None:
    for matcher in (BeMatcher, PatMatcher, OneOfMatcher, LinearMatcher, StarMatcher):
        interp.register(matcher(interp))
