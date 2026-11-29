from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Generator, TYPE_CHECKING

from src.interpreter.control_flow import ControlRequest, EvalStream
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.values import Value
from src.parser.ast.nodes import FormNode


if TYPE_CHECKING:
    from src.interpreter.interpreter import PlannerInterpreter


ArgumentStream = Generator[tuple | ControlRequest]
MatchTask = Generator[ControlRequest, None, bool]
MatchStream = Generator[bool | ControlRequest]


class EffectPolicy(StrEnum):
    CALL = "CALL"
    CUSTOM = "CUSTOM"


class InterpreterHandler(ABC):
    """Имя, интерпретатор и схема аргументов языкового обработчика."""

    name: str
    aliases: tuple[str, ...] = ()
    signature: ArgumentSchema

    def __init__(self, interpreter: PlannerInterpreter) -> None:
        self.interpreter = interpreter

    def get_arguments(self, raw_args: list[FormNode]) -> ArgumentStream:
        yield from self.interpreter.bind_arguments(self.name, self.signature, raw_args)


class InterpreterFunction(InterpreterHandler):
    """CALL откатывает эффекты execute при исчерпании или ошибке. CUSTOM оставляет
    управление отметками обработчику. Закрытие после успеха принимает ветку.
    """

    effects = EffectPolicy.CALL

    @abstractmethod
    def execute(self, args: tuple) -> EvalStream:
        """Выдать результаты для одного подготовленного набора аргументов."""
        raise NotImplementedError


class InterpreterMatcher(InterpreterHandler):
    @abstractmethod
    def match(self, subject: Value, args: tuple) -> MatchStream:
        """Выдать результаты сопоставления для подготовленных аргументов и запросы управления."""
        raise NotImplementedError
