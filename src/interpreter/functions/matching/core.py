from __future__ import annotations

from contextlib import closing

from src.interpreter.control_flow import ControlExhausted, ControlRequest, guard_effects
from src.interpreter.functions.base import MatchStream, MatchTask
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.signals import PlannerFailure
from src.interpreter.values import BracketKind, NIL, PlannerList, ScaleValue
from src.parser.ast.nodes import (
    CallNode, FloatNode, FormNode, IdentNode, IntNode, LListNode, ScaleNode, VarMode, VarRefNode,
)


def _match_variable(pat: VarRefNode, expr, interp) -> bool:
    if pat.mode == VarMode.ASSIGN:
        interp._record_undo_local(pat.name)
        interp.env.set_local(pat.name, expr)
        return True
    if pat.mode == VarMode.READ:
        return interp.env.resolve_local(pat.name).match_value(expr, interp._trail)
    if pat.mode == VarMode.CONST:
        return (
            interp.env.has_constant(pat.name)
            and interp.env.get_constant(pat.name) == expr
        )
    return False


def _is_segmented(pat: FormNode) -> bool:
    if isinstance(pat, VarRefNode):
        return pat.segmented
    if isinstance(pat, CallNode):
        return pat.segmented  # для [] признак segmented=False, для <> признак segmented=True
    return False


def match_bt(pat: FormNode, expr, interp) -> MatchTask:
    """Булева проверка для вызывающего кода, которому достаточно одного совпадения."""
    transferred = False
    with closing(interp.match_results(pat, expr)) as results:
        for item in results:
            if isinstance(item, ControlRequest):
                transferred = True
                yield item
            else:
                return item
        if transferred:
            raise ControlExhausted()
        raise PlannerFailure(message=interp._last_failure or NIL)


def successful_matches(stream: MatchStream, interp) -> MatchStream:
    """Все совпадения с привязками, либо один False после исчерпания несовпадений.

    Пустое вычисление и управляющий переход сами по себе не дают даже False.
    """
    matched = mismatched = False
    with closing(guard_effects(stream, interp._trail)) as choices:
        for item in choices:
            if isinstance(item, ControlRequest):
                yield item
            elif item:
                matched = True
                yield True
            else:
                mismatched = True
    if mismatched and not matched:
        yield False


def pattern_results(pat: FormNode, expr, interp) -> MatchStream:
    if isinstance(pat, IdentNode):
        yield expr == pat.name
    elif isinstance(pat, (IntNode, FloatNode)):
        yield expr == pat.value
    elif isinstance(pat, ScaleNode):
        yield isinstance(expr, ScaleValue) and expr.bits == pat.bits
    elif isinstance(pat, VarRefNode) and not pat.segmented:
        yield _match_variable(pat, expr, interp)
    elif isinstance(pat, LListNode):
        if isinstance(expr, PlannerList) and expr.kind == BracketKind.ROUND:
            yield from interp.match_list(pat.elements, expr.elements)
        else:
            yield False
    elif isinstance(pat, CallNode) and isinstance(pat.head, IdentNode):
        yield from interp.match_call(pat, expr, allow_function=True)
    else:
        raise PlannerRuntimeError(f"Неизвестный сопоставитель: {pat!r}")


def match_pairs(patterns, items, interp) -> MatchStream:
    if not patterns:
        yield True
        return
    with closing(interp.match_results(patterns[0], items[0])) as choices:
        for item in choices:
            if isinstance(item, ControlRequest) or not item:
                yield item
            else:
                yield from match_pairs(patterns[1:], items[1:], interp)


def _segment_results(pat, segment, interp) -> MatchStream:
    if isinstance(pat, VarRefNode):
        yield _match_variable(pat, segment, interp)
    else:
        yield from interp.match_call(pat, segment, allow_function=False)


def match_list_patterns(patterns, items, interp) -> MatchStream:
    if not any(_is_segmented(pat) for pat in patterns):
        if len(patterns) == len(items):
            yield from match_pairs(patterns, items, interp)
        else:
            yield False
        return
    pat, *rest = patterns
    if not _is_segmented(pat):
        if not items:
            yield False
            return
        with closing(interp.match_results(pat, items[0])) as choices:
            for item in choices:
                if isinstance(item, ControlRequest) or not item:
                    yield item
                else:
                    yield from match_list_patterns(rest, items[1:], interp)
        return

    # Минимальная длина сегмента, при которой совпадает весь остаток.
    maximum = len(items) - sum(not _is_segmented(node) for node in rest)
    if maximum < 0:
        yield False
    for length in range(maximum + 1):
        matched = False
        segment = PlannerList(list(items[:length]), kind=BracketKind.ROUND)
        with closing(successful_matches(_segment_results(pat, segment, interp), interp)) as choices:
            for item in choices:
                if isinstance(item, ControlRequest) or not item:
                    yield item
                    continue
                with closing(match_list_patterns(rest, items[length:], interp)) as tails:
                    for tail in tails:
                        if tail is True:
                            matched = True
                        yield tail
        if matched:
            return
