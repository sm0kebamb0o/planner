from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Generator, cast

from src.interpreter.control_flow import ControlRequest
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.functions.matching.core import _is_segmented
from src.interpreter.values import BracketKind, PlannerList, Value
from src.parser.ast.nodes import CallNode, FormNode, IdentNode, LListNode

if TYPE_CHECKING:
    from src.interpreter.interpreter import PlannerInterpreter


class RecommendationMode(StrEnum):
    USE = "USE"
    USE1 = "USE1"
    TRY = "TRY"


@dataclass
class Recommendation:
    mode: RecommendationMode
    patterns: list[FormNode]

    def value(self, index: int = 0) -> PlannerList:
        node = LListNode([IdentNode(self.mode.value), *self.patterns[index:]])
        return cast(PlannerList, codec.ast_to_value(node))


def validate_recommendation(node: FormNode, allow_filter: bool = True) -> None:
    if (not isinstance(node, LListNode) or not node.elements
            or not isinstance(node.elements[0], IdentNode)):
        raise PlannerRuntimeError("Рекомендация: ожидается USE, USE1, TRY или FILTER")
    name = node.elements[0]
    items = node.elements[1:]
    if name.name == "FILTER" and allow_filter:
        if len(items) != 1:
            raise PlannerRuntimeError("FILTER: ожидается одна форма")
        return
    if name.name not in RecommendationMode.__members__ or any(_is_segmented(item) for item in items):
        raise PlannerRuntimeError("Рекомендация: ожидаются USE/USE1/TRY и простые образцы")


def parse_recommendation(node: FormNode) -> Recommendation:
    validate_recommendation(node, allow_filter=False)
    name, *items = cast(LListNode, node).elements
    name = cast(IdentNode, name)
    return Recommendation(RecommendationMode(name.name), items or [CallNode(IdentNode(""), [])])


def recommendation_value(value: Value) -> Recommendation:
    if not isinstance(value, PlannerList) or value.kind != BracketKind.ROUND:
        raise PlannerRuntimeError("Рекомендация должна быть L-списком")
    return parse_recommendation(codec.value_to_pattern(value))


def recommendations(
    node: FormNode | None, interp: PlannerInterpreter,
) -> Generator[Recommendation | None | ControlRequest]:
    if node is None:
        yield parse_recommendation(LListNode([IdentNode(RecommendationMode.USE.value)]))
        return
    validate_recommendation(node)
    elements = cast(LListNode, node).elements
    if cast(IdentNode, elements[0]).name != "FILTER":
        yield parse_recommendation(node)
        return
    with closing(interp.evaluate(elements[1])) as choices:
        for value in choices:
            if isinstance(value, ControlRequest):
                yield value
            elif isinstance(value, PlannerList) and value.kind == BracketKind.ROUND and not value.elements:
                yield None
            else:
                yield recommendation_value(value)
