from dataclasses import dataclass, field
from enum import StrEnum

from src.interpreter.values import Value
from src.parser.ast.nodes import FormNode, LListNode


class TheoremType(StrEnum):
    CONSEQ = "CONSEQ"
    ANTEC = "ANTEC"
    ERASING = "ERASING"


@dataclass
class Theorem:
    name: str
    kind: TheoremType
    declarations: list[tuple[str, FormNode | None]]
    head: LListNode
    body: list[FormNode]
    properties: dict[str, Value] = field(default_factory=dict)
