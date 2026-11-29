from __future__ import annotations

from dataclasses import dataclass
from typing import Union

from src.interpreter.control_flow import EvalStream, eval_in_frame
from src.interpreter.env import Frame
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.functions.arguments import (
    Argument, ArgumentMode, ArgumentSchema, Rest,
)
from src.interpreter.functions.base import (
    EffectPolicy, InterpreterFunction, InterpreterMatcher, MatchStream,
)
from src.interpreter.values import PlannerList, Value
from src.parser.ast.nodes import FormNode, IdentNode, LListNode, VarMode, VarRefNode


@dataclass
class SimpleParam:
    """LAMBDA I или LAMBDA *I"""
    name:         str
    unevaluated:  bool = False  # Не нужно вычислять аргумент


@dataclass
class ListParams:
    """LAMBDA (v1 v2 ...) — позиционные параметры."""
    params: list[tuple[str, bool]]


ParamSpec = Union[SimpleParam, ListParams]


def parse_param_spec(var_node: FormNode) -> ParamSpec:
    if isinstance(var_node, IdentNode):
        return SimpleParam(name=var_node.name, unevaluated=False)

    if isinstance(var_node, VarRefNode) and var_node.mode == VarMode.ASSIGN:
        return SimpleParam(name=var_node.name, unevaluated=True)

    if isinstance(var_node, LListNode):
        params: list[tuple[str, bool]] = []
        for elem in var_node.elements:
            if isinstance(elem, IdentNode):
                params.append((elem.name, False))
            elif isinstance(elem, VarRefNode) and elem.mode == VarMode.ASSIGN:
                params.append((elem.name, True))
            else:
                raise PlannerRuntimeError(
                    f"LAMBDA: неверная спецификация параметра: {elem!r}"
                )
        return ListParams(params=params)

    raise PlannerRuntimeError(
        f"LAMBDA: неверная спецификация параметров: {var_node!r}"
    )


def _quoted(node, context):
    return codec.ast_to_value(node)


def parameter_schema(params: ParamSpec, *, quote_raw: bool = False) -> ArgumentSchema:
    # LAMBDA *X получает узел AST, KAPPA *X получает цитированное значение.
    raw_validator = _quoted if quote_raw else None
    if isinstance(params, SimpleParam):
        if params.unevaluated:
            return ArgumentSchema(rest=Rest(params.name, ArgumentMode.RAW, raw_validator))
        return ArgumentSchema(rest=Rest(params.name))
    return ArgumentSchema(positional=tuple(
        Argument(name, ArgumentMode.RAW, raw_validator) if raw else Argument(name)
        for name, raw in params.params
    ), early_arity=True)


def parameter_bindings(params: ParamSpec, args: tuple) -> dict:
    if isinstance(params, SimpleParam):
        return {params.name: PlannerList(list(args))}
    return {name: value for (name, _), value in zip(params.params, args)}


class PlannerFunction(InterpreterFunction):
    """Функция, определённая через LAMBDA."""

    effects = EffectPolicy.CUSTOM

    def __init__(self, interpreter, name: str, params: ParamSpec, body: FormNode):
        super().__init__(interpreter)
        self.name = name
        self.params = params
        self.body = body
        self.signature = parameter_schema(params)

    def execute(self, args: tuple) -> EvalStream:
        bindings = parameter_bindings(self.params, args)
        frame = Frame(declared=set(bindings), bindings=bindings, is_function=True)
        yield from eval_in_frame(self.interpreter.env, frame, lambda _: self.interpreter.evaluate(self.body))


class PlannerMatcher(InterpreterMatcher):
    """Сопоставитель, определённый через KAPPA."""

    def __init__(self, interpreter, name: str, params: ParamSpec, body: FormNode):
        super().__init__(interpreter)
        self.name = name
        self.params = params
        self.body = body
        self.signature = parameter_schema(params, quote_raw=True)

    def match(self, subject: Value, args: tuple) -> MatchStream:
        bindings = parameter_bindings(self.params, args)
        frame = Frame(declared=set(bindings), bindings=bindings)
        yield from eval_in_frame(self.interpreter.env, frame,
                                 lambda _: self.interpreter.match_results(self.body, subject))
