from dataclasses import dataclass

from src.interpreter.values import Value


@dataclass
class PlannerFailure(BaseException):
    """Сигнал неуспеха в режиме возвратов"""
    message: Value | None = None
    target: str | None = None
