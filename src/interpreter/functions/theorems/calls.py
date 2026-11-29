from __future__ import annotations

from contextlib import closing

from src.interpreter.control_flow import ControlExhausted, ControlRequest, EvalStream
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.functions.matching.t_patterns import capture_t_pattern, validate_t_pattern
from src.interpreter.functions.theorems.context import TheoremContext, scoped_context
from src.interpreter.functions.theorems.recommendations import (
    RecommendationMode, recommendations, validate_recommendation,
)
from src.interpreter.functions.theorems.runtime import Attempt, invoke_theorem
from src.interpreter.functions.theorems.selection import select_theorems
from src.interpreter.functions.utils import as_ident
from src.interpreter.signals import PlannerFailure
from src.interpreter.theorems import TheoremType
from src.interpreter.values import NIL
from src.parser.ast.nodes import FormNode, IdentNode, LListNode


class Achieve(InterpreterFunction):
    name = "ACHIEVE"
    signature = ArgumentSchema.fsubr("pattern", optional=("recommendation",))
    kind = TheoremType.CONSEQ

    def get_arguments(self, args):
        self.signature.check_arity(self.name, args)
        rec = args[1] if len(args) == 2 else None
        if rec is not None:
            validate_recommendation(rec)
        pattern = self.interpreter.resolve_pattern(args[0])
        validate_t_pattern(pattern)
        with closing(recommendations(rec, self.interpreter)) as choices:
            for item in choices:
                yield item if isinstance(item, ControlRequest) else (pattern, item)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        pattern, recommendation = args
        # None означает, что FILTER вернул (). Пропущенная рекомендация становится (USE).
        if recommendation is None:
            yield NIL
            return
        goal = capture_t_pattern(pattern, interp.env)
        yield from select_theorems(pattern, goal, self.kind, recommendation, self.name, interp)


class Draw(Achieve):
    name = "DRAW"
    kind = TheoremType.ANTEC


class Change(Achieve):
    name = "CHANGE"
    kind = TheoremType.ERASING


class Apply(InterpreterFunction):
    name = "APPLY"
    signature = ArgumentSchema.fsubr("pattern", "theorem")

    def get_arguments(self, args):
        self.signature.check_arity(self.name, args)
        interp = self.interpreter
        pattern = interp.resolve_pattern(args[0])
        validate_t_pattern(pattern)
        with closing(interp.evaluate(args[1])) as choices:
            for item in choices:
                if isinstance(item, ControlRequest):
                    yield item
                else:
                    yield pattern, as_ident(item, float_digits=interp._float_digits)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        pattern, name = args
        theorem = interp._theorems.get(name)
        if theorem is None:
            raise PlannerFailure("APPLY")
        goal = capture_t_pattern(pattern, interp.env)
        context = TheoremContext(theorem.kind, goal, apply_name=name)
        attempt = Attempt()
        gen = invoke_theorem(theorem, goal, attempt, interp)
        succeeded = False
        stream = scoped_context(context, gen, interp)
        try:
            for item in stream:
                if not isinstance(item, ControlRequest):
                    succeeded = True
                yield item
        finally:
            stream.close()
        if attempt.transferred and not succeeded:
            raise ControlExhausted()
        raise PlannerFailure("APPLY")


class Goal(InterpreterFunction):
    name = "GOAL"
    signature = ArgumentSchema.fsubr("pattern", optional=("option1", "option2"))

    def get_arguments(self, args):
        self.signature.check_arity(self.name, args)
        interp = self.interpreter
        test: LListNode | None = None
        rec: FormNode | None = None
        for option in args[1:]:
            if (isinstance(option, LListNode) and option.elements
                    and isinstance(option.elements[0], IdentNode)
                    and option.elements[0].name == "TEST"):
                if test is not None or len(option.elements) < 3 or len(option.elements) % 2 != 1:
                    raise PlannerRuntimeError("GOAL: TEST требует пары свойство/образец")
                test = option
            else:
                validate_recommendation(option)
                if rec is not None:
                    raise PlannerRuntimeError("GOAL: повторная рекомендация")
                rec = option
        pattern = interp.resolve_pattern(args[0])
        validate_t_pattern(pattern)

        with closing(recommendations(rec, interp)) as choices:
            for item in choices:
                yield item if isinstance(item, ControlRequest) else (pattern, test, item)

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        pattern, test, recommendation = args
        captured = capture_t_pattern(pattern, interp.env)
        search = interp.search(
            pattern, test.elements[1:] if test is not None else [],
            first_only=(recommendation is not None
                        and recommendation.mode == RecommendationMode.USE1),
        )
        try:
            yield from search
        finally:
            search.close()
        if recommendation is None:
            yield NIL
            return
        yield from select_theorems(pattern, captured, TheoremType.CONSEQ, recommendation, "ACHIEVE", interp)
