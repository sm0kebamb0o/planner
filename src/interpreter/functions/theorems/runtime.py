from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.interpreter.control_flow import (
    ControlExhausted, ControlRequest, EvalStream, GoRequest, ReturnRequest, eval_in_frame,
)
from src.interpreter.env import Frame
from src.interpreter.functions.matching.t_patterns import ScopedTPattern, capture_t_pattern
from src.interpreter.signals import PlannerFailure
from src.interpreter.theorems import Theorem
from src.interpreter.values import NIL, Value
from src.parser.ast.nodes import IdentNode


if TYPE_CHECKING:
    from src.interpreter.interpreter import PlannerInterpreter


@dataclass
class Attempt:
    only_rejected: bool = True
    transferred: bool = False
    failure: Value | None = None


def _body(
    theorem: Theorem, goal: ScopedTPattern, frame: Frame, attempt: Attempt,
    interp: PlannerInterpreter, index: int = 0,
) -> EvalStream:
    if index == len(theorem.declarations):
        head = capture_t_pattern(theorem.head, interp.env)
        if not interp.match_t(goal, head):
            return
        attempt.only_rejected = False
        yield from interp.evaluate_prog_body(frame, theorem.body, 0, NIL)
        return
    name, initial = theorem.declarations[index]
    if initial is None:
        yield from _body(theorem, goal, frame, attempt, interp, index + 1)
        return
    gen = interp.evaluate(initial)
    initialized = False
    try:
        for item in gen:
            initialized = True
            if isinstance(item, ControlRequest):
                if item.target is not frame:
                    yield item
                elif isinstance(item, GoRequest):
                    attempt.only_rejected = False
                    yield from interp.evaluate_prog_body(frame, theorem.body, item.index, NIL)
                elif isinstance(item, ReturnRequest):
                    yield item.value
                continue
            mark = interp._trail.mark()
            interp._record_undo_local(name)
            interp.env.set_local(name, item)
            yield from _body(theorem, goal, frame, attempt, interp, index + 1)
            interp._trail.undo_to(mark)
        if not initialized:
            attempt.only_rejected = False
    finally:
        gen.close()


def _attempt_results(
    gen: EvalStream, attempt: Attempt, interp: PlannerInterpreter, mark: int,
) -> EvalStream:
    """Передаёт результаты попытки и обрабатывает её неуспех до снятия кадра."""
    try:
        for item in gen:
            if isinstance(item, ControlRequest):
                attempt.transferred = True
            yield item
        attempt.failure = interp._last_failure
        interp._trail.undo_to(mark)
    except GeneratorExit:
        raise
    except PlannerFailure as failure:
        attempt.only_rejected = False
        interp._trail.undo_to(mark)
        if isinstance(failure, ControlExhausted) or failure.target is not None:
            raise
        attempt.failure = failure.message if failure.message is not None else NIL
    except BaseException:
        interp._trail.undo_to(mark)
        raise
    finally:
        gen.close()


def invoke_theorem(
    theorem: Theorem, goal: ScopedTPattern, attempt: Attempt, interp: PlannerInterpreter,
) -> EvalStream:
    """Выполняет попытку вызова в собственном локальном кадре."""
    mark = interp._trail.mark()
    frame = Frame(
        declared={name for name, _ in theorem.declarations},
        labels={node.name: i for i, node in enumerate(theorem.body) if isinstance(node, IdentNode)},
        is_prog=True,
    )
    yield from eval_in_frame(
        interp.env, frame,
        lambda active: _attempt_results(_body(theorem, goal, active, attempt, interp), attempt, interp, mark),
    )
