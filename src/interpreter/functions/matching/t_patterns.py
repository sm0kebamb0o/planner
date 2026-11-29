from __future__ import annotations

from dataclasses import dataclass

from src.interpreter.env import Environment, VariableRef
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.logic import (
    ListTerm, Term, UNKNOWN, term_value, unify, value_term,
)
from src.interpreter.trail import Trail
from src.interpreter.values import BracketKind, PlannerList
from src.parser.ast.nodes import (
    FloatNode, FormNode, IdentNode, IntNode, LListNode, ScaleNode, VarMode, VarRefNode,
)


@dataclass(frozen=True)
class _VariablePattern:
    variable: VariableRef
    mode: VarMode


@dataclass(frozen=True)
class _ListPattern:
    elements: tuple[Pattern, ...]
    kind: BracketKind = BracketKind.ROUND


@dataclass(frozen=True)
class _UndefinedConstant:
    name: str


Pattern = Term | _VariablePattern | _ListPattern | _UndefinedConstant


@dataclass(frozen=True)
class ScopedTPattern:
    """Образец с адресами переменных вместо поиска их имён при сопоставлении."""

    root: _ListPattern | ListTerm


class _Mismatch(Exception):
    pass


def validate_t_pattern(node: FormNode) -> None:
    if not isinstance(node, LListNode):
        raise PlannerRuntimeError("T-образец должен быть L-списком")
    _validate_element(node)


def _validate_element(node: FormNode) -> None:
    if isinstance(node, LListNode):
        for child in node.elements:
            _validate_element(child)
    elif isinstance(node, VarRefNode) and not node.segmented:
        return
    elif not isinstance(node, (IdentNode, IntNode, FloatNode, ScaleNode)):
        raise PlannerRuntimeError(
            "T-образец не допускает вызовы, сопоставители и сегментные элементы"
        )


def capture_t_pattern(node: FormNode, env: Environment) -> ScopedTPattern:
    """Зафиксировать адреса до введения локального кадра другой стороны.

    Захват не меняет переменные. Префиксы * обрабатываются только при
    сопоставлении, слева направо, а не заранее во всём образце.
    """
    validate_t_pattern(node)

    def capture(element):
        if isinstance(element, LListNode):
            return _ListPattern(tuple(capture(child) for child in element.elements))
        if isinstance(element, VarRefNode):
            if element.mode == VarMode.CONST:
                if not env.has_constant(element.name):
                    return _UndefinedConstant(element.name)
                return value_term(env.get_constant(element.name))
            return _VariablePattern(env.resolve_local(element.name), element.mode)
        return value_term(codec.ast_to_value(element))

    return ScopedTPattern(capture(node))


def capture_t_value(value: PlannerList) -> ScopedTPattern:
    """Факт — готовое выражение: скобки и маркеры переменных остаются данными."""
    if not isinstance(value, PlannerList) or value.kind != BracketKind.ROUND:
        raise PlannerRuntimeError("Факт для вызова теоремы должен быть L-списком")
    return ScopedTPattern(value_term(value))


def _contains_variable(pattern: Pattern, variable: VariableRef) -> bool:
    if isinstance(pattern, _VariablePattern):
        return pattern.variable == variable
    return (isinstance(pattern, _ListPattern)
            and any(_contains_variable(child, variable) for child in pattern.elements))


def _term(pattern: Pattern, trail: Trail) -> Term:
    if isinstance(pattern, _VariablePattern):
        return pattern.variable.state(trail, fresh=pattern.mode == VarMode.ASSIGN)
    if isinstance(pattern, _ListPattern):
        return ListTerm(tuple(_term(child, trail) for child in pattern.elements))
    if isinstance(pattern, _UndefinedConstant):
        raise _Mismatch()
    return pattern


def _match(left: Pattern, right: Pattern, trail: Trail) -> bool:
    if isinstance(left, _UndefinedConstant) or isinstance(right, _UndefinedConstant):
        return False
    if isinstance(left, (_ListPattern, ListTerm)) and isinstance(right, (_ListPattern, ListTerm)):
        if left.kind != right.kind or len(left.elements) != len(right.elements):
            return False
        return all(_match(a, b, trail) for a, b in zip(left.elements, right.elements))
    if isinstance(left, _VariablePattern):
        state = _term(left, trail)
        # Проверяем адреса до сброса вложенных *X: иначе X с (A *X)
        # ошибочно превратится в ограничение на независимую новую переменную.
        if (isinstance(right, _ListPattern) and term_value(state) is UNKNOWN
                and _contains_variable(right, left.variable)):
            return False
        return unify(state, _term(right, trail), trail)
    if isinstance(right, _VariablePattern):
        return _match(right, left, trail)
    return unify(_term(left, trail), _term(right, trail), trail)


def match_t(left: ScopedTPattern, right: ScopedTPattern, trail: Trail) -> bool:
    """Атомарное сопоставление: успех сохраняет эффекты до внешнего отката.

    Сопоставление детерминировано и не выдаёт значений через yield. Генератор
    вызова теоремы владеет отметкой, продолжениями и принятием результата.
    """
    mark = trail.mark()
    try:
        if _match(left.root, right.root, trail):
            return True
    except _Mismatch:
        pass
    except BaseException:
        trail.undo_to(mark)
        raise
    trail.undo_to(mark)
    return False


def t_pattern_key(pattern: ScopedTPattern):
    """Ключ активной цели для UNIQUE: неизвестные переменные сохраняют имя/префикс."""
    def key(element):
        if isinstance(element, _VariablePattern):
            value = element.variable.value()
            if value is UNKNOWN:
                return element.mode, element.variable.name
            return key(value_term(value))
        if isinstance(element, (_ListPattern, ListTerm)):
            return element.kind, tuple(key(child) for child in element.elements)
        return element

    return key(pattern.root)
