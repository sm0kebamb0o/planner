from __future__ import annotations

from contextlib import closing
from typing import TYPE_CHECKING

from src.interpreter.control_flow import ControlExhausted, ControlRequest, EvalStream, guard_effects
from src.interpreter.functions import codec
from src.interpreter.functions.matching.t_patterns import ScopedTPattern, capture_t_value
from src.interpreter.functions.theorems.context import TheoremContext, scoped_context
from src.interpreter.functions.theorems.recommendations import (
    Recommendation, RecommendationMode, recommendations,
)
from src.interpreter.functions.theorems.runtime import Attempt, invoke_theorem
from src.interpreter.signals import PlannerFailure
from src.interpreter.theorems import TheoremType
from src.interpreter.values import BracketKind, NIL, PlannerList, T
from src.parser.ast.nodes import (
    FloatNode, FormNode, IdentNode, IntNode, LListNode, ScaleNode, VarRefNode,
)


if TYPE_CHECKING:
    from src.interpreter.interpreter import PlannerInterpreter


def compatible_heads(left: LListNode | PlannerList, right: LListNode) -> bool:
    """Отбор без присваиваний; left — AST T-образца или готовый L-список."""
    if len(left.elements) != len(right.elements):
        return False
    for a, b in zip(left.elements, right.elements):
        if isinstance(a, VarRefNode) or isinstance(b, VarRefNode):
            continue
        if isinstance(a, (LListNode, PlannerList)) and isinstance(b, LListNode):
            if (isinstance(a, PlannerList) and a.kind != BracketKind.ROUND
                    or len(a.elements) != len(b.elements)):
                return False
        elif isinstance(a, (LListNode, PlannerList)) or isinstance(b, LListNode):
            return False
        else:
            value = codec.ast_to_value(a) if isinstance(a, (IdentNode, IntNode, FloatNode, ScaleNode)) else a
            if value != codec.ast_to_value(b):
                return False
    return True


def select_theorems(
    pattern: LListNode | PlannerList, goal: ScopedTPattern, kind: TheoremType,
    recommendation: Recommendation, name: str, interp: PlannerInterpreter,
) -> EvalStream:
    possibilities = [name for name, theorem in interp._theorems.items()
                     if theorem.kind == kind and compatible_heads(pattern, theorem.head)]
    context = TheoremContext(kind, goal, recommendation, possibilities)
    yield from scoped_context(context, _select(context, name, interp), interp)


def _name_matches(pattern, name, explicit, interp):
    if explicit:
        yield True
        return
    try:
        yield from interp.match_results(pattern, name)
    except PlannerFailure as failure:
        if isinstance(failure, ControlExhausted) or failure.target is not None:
            raise


def _try_name(context, pattern, name, explicit, interp):
    """Перебрать привязки имени и тело под каждой из них. TRY принимает первый успех."""
    mode = context.recommendation.mode
    transferred = yielded = False
    failed_attempt = None
    with closing(_name_matches(pattern, name, explicit, interp)) as matches:
        for match in matches:
            if isinstance(match, ControlRequest):
                transferred = True
                yield match
                continue
            theorem = interp._theorems.get(name)
            if not match or theorem is None or theorem.kind != context.kind:
                continue
            if name in context.possibilities:
                context.possibilities.remove(name)
            attempt = Attempt()
            with closing(invoke_theorem(theorem, context.goal, attempt, interp)) as body:
                for item in body:
                    if isinstance(item, ControlRequest):
                        transferred = True
                        yield item
                    elif mode == RecommendationMode.TRY:
                        return True
                    else:
                        yielded = True
                        yield item
                        if mode == RecommendationMode.USE1:
                            return True
            if mode == RecommendationMode.TRY and not attempt.only_rejected:
                if attempt.transferred:
                    raise ControlExhausted()
                failed_attempt = attempt
            if context.pending is not None:
                break
    if transferred and not yielded:
        raise ControlExhausted()
    if failed_attempt is not None:
        raise PlannerFailure(failed_attempt.failure)
    return False


def _select(context: TheoremContext, name: str, interp: PlannerInterpreter) -> EvalStream:
    while context.index < len(context.recommendation.patterns):
        recommendation = context.recommendation
        pattern = recommendation.patterns[context.index]
        explicit = isinstance(pattern, IdentNode)
        names = [pattern.name] if explicit else list(context.possibilities)
        for candidate in names:
            theorem = interp._theorems.get(candidate)
            if theorem is None or theorem.kind != context.kind:
                continue
            mark = interp._trail.mark()
            accepted = yield from _try_name(context, pattern, candidate, explicit, interp)
            if accepted and recommendation.mode == RecommendationMode.USE1:
                return
            if not accepted:
                interp._trail.undo_to(mark)
            if context.pending is not None:
                context.recommendation = context.pending
                context.pending = None
                context.index = 0
                break
        else:
            context.index += 1
    if context.recommendation.mode == RecommendationMode.TRY:
        yield T
    else:
        raise PlannerFailure(name)


def call_fact_theorems(
    value: PlannerList, recommendation: FormNode, interp: PlannerInterpreter,
    kind: TheoremType, name: str,
) -> EvalStream:
    """Вызвать обработчики факта без преобразования данных в код образца."""
    with closing(recommendations(recommendation, interp)) as choices:
        for prepared in choices:
            if isinstance(prepared, ControlRequest):
                yield prepared
            elif prepared is None:
                yield NIL
            else:
                goal = capture_t_value(value)
                selected = select_theorems(value, goal, kind, prepared, name, interp)
                try:
                    yield from guard_effects(selected, interp._trail)
                except PlannerFailure as failure:
                    if isinstance(failure, ControlExhausted) or failure.target is not None:
                        raise
                    interp._last_failure = failure.message if failure.message is not None else NIL
