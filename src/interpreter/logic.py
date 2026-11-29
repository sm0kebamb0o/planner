from __future__ import annotations

from dataclasses import dataclass

from src.interpreter.trail import Trail
from src.interpreter.values import BracketKind, PlannerList, ScaleValue, Value


@dataclass(eq=False)
class LogicVar:
    binding: Term | None = None


@dataclass(frozen=True)
class ListTerm:
    elements: tuple[Term, ...]
    kind: BracketKind = BracketKind.ROUND


Term = LogicVar | ListTerm | int | float | str | ScaleValue
UNKNOWN = object()


def value_term(value: Value) -> Term:
    if isinstance(value, PlannerList):
        return ListTerm(tuple(value_term(item) for item in value.elements), value.kind)
    return value


def dereference(term: Term) -> Term:
    # Без сжатия путей: чтение не изменяет состояние и не требует отмены.
    while isinstance(term, LogicVar) and term.binding is not None:
        term = term.binding
    return term


def term_value(term: Term) -> Value | object:
    """Материализовать значение; UNKNOWN означает наличие неизвестного узла."""
    term = dereference(term)
    if isinstance(term, LogicVar):
        return UNKNOWN
    if isinstance(term, ListTerm):
        elements = []
        for child in term.elements:
            value = term_value(child)
            if value is UNKNOWN:
                return UNKNOWN
            elements.append(value)
        return PlannerList(elements, term.kind)
    return term


def _occurs(variable: LogicVar, term: Term) -> bool:
    pending = [term]
    seen = set()
    while pending:
        current = dereference(pending.pop())
        if current is variable:
            return True
        if isinstance(current, ListTerm) and id(current) not in seen:
            seen.add(id(current))
            pending.extend(current.elements)
    return False


def unify(left: Term, right: Term, trail: Trail) -> bool:
    """Объединить ограничения; несовпадение и ошибки отменяют всю попытку."""
    mark = trail.mark()
    pending = [(left, right)]
    try:
        while pending:
            left, right = pending.pop()
            left, right = dereference(left), dereference(right)
            if left is right:
                continue
            if isinstance(right, LogicVar) and not isinstance(left, LogicVar):
                left, right = right, left
            if isinstance(left, LogicVar):
                if _occurs(left, right):
                    trail.undo_to(mark)
                    return False
                trail.push_undo(lambda node=left: setattr(node, "binding", None))
                left.binding = right
            elif isinstance(left, ListTerm) and isinstance(right, ListTerm):
                if left.kind != right.kind or len(left.elements) != len(right.elements):
                    trail.undo_to(mark)
                    return False
                pending.extend(reversed(tuple(zip(left.elements, right.elements))))
            elif isinstance(left, ListTerm) or isinstance(right, ListTerm) or left != right:
                trail.undo_to(mark)
                return False
        return True
    except BaseException:
        trail.undo_to(mark)
        raise
