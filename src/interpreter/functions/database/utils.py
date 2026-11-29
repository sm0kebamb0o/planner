from __future__ import annotations

from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.signals import PlannerFailure
from src.interpreter.values import BracketKind, NIL, PlannerList
from src.parser.ast.nodes import IdentNode, LListNode


def record_properties(db, record_id):
    entry = db.get(record_id)
    return entry.properties if entry is not None else None


def _assertion(value):
    if not isinstance(value, PlannerList) or value.kind != BracketKind.ROUND:
        raise PlannerRuntimeError("База данных: утверждение должно быть L-списком")
    return value


def _options(name, nodes, allowed):
    result = {}
    for node in nodes:
        if not (isinstance(node, LListNode) and node.elements
                and isinstance(node.elements[0], IdentNode)):
            raise PlannerRuntimeError(f"{name}: ожидается аргумент WITH, TEST или ELSE")
        tag = node.elements[0].name
        if tag in {"USE", "USE1", "TRY", "FILTER"}:
            if "REC" not in allowed:
                raise PlannerRuntimeError(f"{name}: рекомендации в этой операции недопустимы")
            if "REC" in result:
                raise PlannerRuntimeError(f"{name}: повторная рекомендация")
            result["REC"] = node
            continue
        if tag not in allowed or tag in result:
            raise PlannerRuntimeError(f"{name}: недопустимый или повторный аргумент {tag}")
        items = node.elements[1:]
        if tag in {"WITH", "TEST"} and (not items or len(items) % 2):
            raise PlannerRuntimeError(f"{name}: {tag} требует пары имя/значение")
        if tag == "ELSE" and len(items) > 1:
            raise PlannerRuntimeError(f"{name}: ELSE принимает не более одной формы")
        result[tag] = items
    return result


def _else(options, interp):
    if "ELSE" not in options:
        yield NIL
        return
    if not options["ELSE"]:
        raise PlannerFailure()
    yield from interp.evaluate(options["ELSE"][0])
