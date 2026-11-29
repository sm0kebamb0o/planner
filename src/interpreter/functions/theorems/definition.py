from src.interpreter.database import property_map
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.functions.matching.t_patterns import validate_t_pattern
from src.interpreter.theorems import Theorem, TheoremType
from src.interpreter.values import Value
from src.parser.ast.nodes import FormNode, IdentNode, LListNode


def define_theorem(
    name: str, description: LListNode, properties: FormNode | None = None,
) -> Theorem:
    """Собирает определение теоремы из проверенных частей без выполнения форм."""
    kind = _parse_type(description)
    variables, head, *body = description.elements[1:]
    return Theorem(
        name=name,
        kind=kind,
        declarations=_parse_declarations(variables),
        head=_parse_head(head),
        body=body,
        properties=_parse_properties(properties),
    )


def _parse_type(description: LListNode) -> TheoremType:
    """Проверяет структуру описания и определяет тип теоремы."""
    elements = description.elements
    keyword = elements[0] if elements else None
    if (len(elements) < 4 or not isinstance(keyword, IdentNode)
            or keyword.name not in TheoremType.__members__):
        raise PlannerRuntimeError("DEFINE: ожидается (тип переменные T-образец тело...)")
    return TheoremType(keyword.name)


def _parse_declarations(variables: FormNode) -> list[tuple[str, FormNode | None]]:
    """Разбирает локальные переменные и сохраняет AST их начальных значений."""
    if not isinstance(variables, LListNode):
        raise PlannerRuntimeError("DEFINE: переменные теоремы должны быть L-списком")
    declarations: list[tuple[str, FormNode | None]] = []
    for decl in variables.elements:
        if isinstance(decl, IdentNode):
            declarations.append((decl.name, None))
        elif (isinstance(decl, LListNode) and len(decl.elements) == 2
              and isinstance(decl.elements[0], IdentNode)):
            declarations.append((decl.elements[0].name, decl.elements[1]))
        else:
            raise PlannerRuntimeError("DEFINE: неверное объявление переменной теоремы")
    return declarations


def _parse_head(head: FormNode) -> LListNode:
    """Проверяет голову теоремы и возвращает её как T-образец."""
    if not isinstance(head, LListNode):
        raise PlannerRuntimeError("T-образец должен быть L-списком")
    validate_t_pattern(head)
    return head


def _parse_properties(properties: FormNode | None) -> dict[str, Value]:
    """Преобразует невыполняемый список свойств в словарь значений."""
    if properties is None:
        return {}
    if not isinstance(properties, LListNode) or not properties.elements:
        raise PlannerRuntimeError("DEFINE: ожидается непустой L-список свойств")
    return property_map(codec.ast_to_value(properties))
