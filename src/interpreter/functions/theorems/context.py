from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from src.interpreter.control_flow import EvalStream, eval_in_frame
from src.interpreter.env import Frame
from src.interpreter.functions.matching.t_patterns import ScopedTPattern
from src.interpreter.functions.theorems.recommendations import Recommendation
from src.interpreter.theorems import TheoremType

if TYPE_CHECKING:
    from src.interpreter.interpreter import PlannerInterpreter


@dataclass
class TheoremContext:
    kind: TheoremType
    goal: ScopedTPattern
    recommendation: Recommendation | None = None
    possibilities: list[str] = field(default_factory=list)
    index: int = 0
    apply_name: str | None = None
    pending: Recommendation | None = None


def active_contexts(interp: PlannerInterpreter) -> list[TheoremContext]:
    return [frame.theorem_context for frame in interp.env._frames
            if frame.theorem_context is not None]


def nearest_context(interp: PlannerInterpreter) -> TheoremContext | None:
    contexts = active_contexts(interp)
    return contexts[-1] if contexts else None


def scoped_context(
    context: TheoremContext, gen: EvalStream, interp: PlannerInterpreter,
) -> EvalStream:
    frame = Frame(theorem_context=context)
    yield from eval_in_frame(interp.env, frame, lambda active: gen)
