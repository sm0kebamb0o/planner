from dataclasses import dataclass
from typing import Callable, Generator, TypeVar

from src.interpreter.env import Environment, Frame
from src.interpreter.signals import PlannerFailure
from src.interpreter.trail import Trail
from src.interpreter.values import Value


@dataclass(frozen=True)
class ControlRequest:
    target: Frame


@dataclass(frozen=True)
class GoRequest(ControlRequest):
    index: int


@dataclass(frozen=True)
class ReturnRequest(ControlRequest):
    value: Value


EvalItem = Value | ControlRequest
EvalStream = Generator[EvalItem]


def eval_in_frame(
    env: Environment, frame: Frame, body: Callable[[Frame], EvalStream],
) -> EvalStream:
    """Выполняет поток в кадре, скрывая локальные кадры при выдаче обычного значения.

    Запросы управления передаются без дополнительного снятия кадров. Дочерний
    генератор закрывается до выхода из области кадра; журнал эффектов не меняется.
    """
    index = env.frame_depth()
    with env.frame_scope(frame):
        gen = body(frame)
        try:
            for item in gen:
                if isinstance(item, ControlRequest):
                    yield item
                else:
                    with env.suspend_frames(index):
                        yield item
        finally:
            gen.close()


Item = TypeVar("Item")


def guard_effects(gen: Generator[Item], trail: Trail) -> Generator[Item]:
    """Откатить исчерпанное/ошибочное вычисление; close принимает текущий успех."""
    mark = trail.mark()
    try:
        yield from gen
        trail.undo_to(mark)
    except GeneratorExit:
        raise
    except BaseException:
        trail.undo_to(mark)
        raise
    finally:
        gen.close()


class ControlExhausted(PlannerFailure):
    """После передачи управления значения исчерпаны; запасной результат не создаётся.

    Возникает только при исчерпании возобновлённого потока и не используется
    для передачи управления через активные генераторы.
    """
