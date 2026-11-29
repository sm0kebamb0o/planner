from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Callable

from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.utils import as_ident, as_int, as_number, as_scale, check_arity


class ArgumentMode(StrEnum):
    RAW = "RAW"
    EVALUATE = "EVALUATE"


@dataclass(frozen=True)
class ArgumentContext:
    function_name: str
    float_digits: int


ArgumentValidator = Callable[[object, ArgumentContext], object]


def number(value: object, context: ArgumentContext) -> int | float:
    return as_number(context.function_name, value, float_digits=context.float_digits)


def integer(value: object, context: ArgumentContext) -> int:
    return as_int(context.function_name, value, float_digits=context.float_digits)


def scale(value: object, context: ArgumentContext):
    return as_scale(context.function_name, value, float_digits=context.float_digits)


def identifier(value: object, context: ArgumentContext) -> str:
    try:
        return as_ident(value, float_digits=context.float_digits)
    except PlannerRuntimeError as error:
        raise PlannerRuntimeError(f"{context.function_name}: {error}") from error


@dataclass(frozen=True)
class Argument:
    name: str
    mode: ArgumentMode = ArgumentMode.EVALUATE
    validator: ArgumentValidator | None = None
    optional: bool = False


@dataclass(frozen=True)
class Rest:
    name: str
    mode: ArgumentMode = ArgumentMode.EVALUATE
    validator: ArgumentValidator | None = None
    minimum: int = 0


@dataclass(frozen=True)
class ArgumentSchema:
    """Структура аргументов и проверка после получения всего набора.

    early_arity предназначен для форм с невыполняемыми аргументами. Обычный
    SUBR сначала вычисляет все аргументы, даже при ошибке их количества.
    Валидаторы не должны выполнять формы или изменять состояние программы.
    """

    positional: tuple[Argument, ...] = ()
    rest: Rest | None = None
    early_arity: bool = False

    def __post_init__(self) -> None:
        optional = False
        for argument in self.positional:
            if optional and not argument.optional:
                raise ValueError("Обязательный аргумент следует за необязательным")
            optional |= argument.optional
        if self.rest is not None and self.rest.minimum < 0:
            raise ValueError("Минимальное число аргументов не может быть отрицательным")
        if optional and self.rest is not None:
            raise ValueError("Необязательные позиционные аргументы несовместимы с Rest")

    def get_argument(self, index: int) -> Argument | Rest:
        if index < len(self.positional):
            return self.positional[index]
        if self.rest is not None:
            return self.rest
        # Лишние аргументы SUBR тоже вычисляются до проверки количества.
        return Argument("extra")

    def check_arity(self, name: str, values: tuple | list) -> None:
        minimum = sum(not argument.optional for argument in self.positional)
        if self.rest is None:
            maximum = len(self.positional)
        else:
            minimum += self.rest.minimum
            maximum = max(minimum, len(values))
        check_arity(name, values, minimum, maximum)

    def validate(self, values: tuple, context: ArgumentContext) -> tuple:
        self.check_arity(context.function_name, values)
        result = []
        for index, value in enumerate(values):
            validator = self.get_argument(index).validator
            result.append(validator(value, context) if validator else value)
        return tuple(result)

    @classmethod
    def subr(
        cls, *required: str, optional: tuple[str, ...] = (), rest: str | None = None,
        validator: ArgumentValidator | None = None,
    ) -> ArgumentSchema:
        """Вычислить все аргументы до проверки количества и типов."""
        return cls._create(ArgumentMode.EVALUATE, required, optional, rest, validator)

    @classmethod
    def fsubr(
        cls, *required: str, optional: tuple[str, ...] = (), rest: str | None = None,
    ) -> ArgumentSchema:
        """Проверить количество и передать формы без вычисления."""
        return cls._create(ArgumentMode.RAW, required, optional, rest, None)

    @classmethod
    def _create(
        cls,
        mode: ArgumentMode,
        required: tuple[str, ...],
        optional: tuple[str, ...],
        rest: str | None,
        validator: ArgumentValidator | None,
    ) -> ArgumentSchema:
        positional = [Argument(name, mode, validator) for name in required]
        positional.extend(Argument(name, mode, validator, optional=True) for name in optional)
        return cls(
            positional=tuple(positional),
            rest=Rest(rest, mode, validator) if rest is not None else None,
            early_arity=(mode == ArgumentMode.RAW),
        )


LIST_ELEMENTS = ArgumentSchema.subr(rest="elements")
