from __future__ import annotations

from copy import deepcopy

from src.interpreter.control_flow import EvalStream
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.functions.matching.t_patterns import t_pattern_key
from src.interpreter.functions.theorems.context import active_contexts, nearest_context
from src.interpreter.functions.theorems.recommendations import recommendation_value
from src.interpreter.signals import PlannerFailure
from src.interpreter.values import PlannerList, T


class Getposs(InterpreterFunction):
    name = "GETPOSS"
    signature = ArgumentSchema.subr()

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        context = nearest_context(interp)
        if context is None:
            raise PlannerFailure("GETPOSS")
        yield PlannerList(list(context.possibilities))


class Getrec(InterpreterFunction):
    name = "GETREC"
    signature = ArgumentSchema.subr()

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        context = nearest_context(interp)
        if context is None:
            raise PlannerFailure("GETREC")
        if context.apply_name is not None:
            yield context.apply_name
            return
        assert context.recommendation is not None
        yield context.recommendation.value(context.index)


class Putrec(InterpreterFunction):
    name = "PUTREC"
    signature = ArgumentSchema.subr("recommendation")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        context = nearest_context(interp)
        if context is None or context.apply_name is not None:
            raise PlannerFailure("PUTREC")
        context.pending = recommendation_value(args[0])
        yield deepcopy(args[0])


class Unique(InterpreterFunction):
    name = "UNIQUE"
    signature = ArgumentSchema.subr()

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        contexts = active_contexts(interp)
        if not contexts:
            raise PlannerFailure("UNIQUE")
        current = contexts[-1]
        key = t_pattern_key(current.goal)
        if any(context.kind == current.kind and t_pattern_key(context.goal) == key
               for context in contexts[:-1]):
            raise PlannerFailure("UNIQUE")
        yield T
