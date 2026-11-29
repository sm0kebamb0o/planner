from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Iterator

from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.logic import LogicVar, UNKNOWN, term_value, unify, value_term
from src.interpreter.trail import Trail
from src.interpreter.values import Value

if TYPE_CHECKING:
    from src.interpreter.functions.theorems.context import TheoremContext


@dataclass
class Frame:
    """Фрейм стека вызовов

    declared: имена переменных, ОПИСАННЫХ в этом фрейме
    bindings: обычные значения; logical: текущие состояния T-переменных.
              Имя без значения может присутствовать в logical; get_local
              и has_value учитывают определённость всего терма.
    labels:   метки для GO (только в PROG-фреймах)
    is_prog:  True — фрейм создан PROG (цель для RETURN)
    is_function: True — граница LAMBDA, которую GO не пересекает
    """
    declared : set[str]         = field(default_factory=set)
    bindings : dict[str, Value] = field(default_factory=dict)
    labels   : dict[str, int]   = field(default_factory=dict)
    is_prog  :  bool            = False
    is_function: bool          = False
    # Для каждого имени используется либо bindings, либо logical, но не оба.
    logical: dict[str, LogicVar] = field(default_factory=dict)
    theorem_context: TheoremContext | None = None


@dataclass(frozen=True, eq=False)
class VariableRef:
    """Адрес переменной, сохраняющий владельца при снятии/затенении кадра."""

    frame: Frame
    name: str

    def __eq__(self, other):
        """Сравнивает адреса по имени переменной и идентичности кадра."""
        return (isinstance(other, VariableRef)
                and self.frame is other.frame and self.name == other.name)

    def __hash__(self):
        """Вычисляет хеш адреса по идентичности кадра и имени переменной."""
        return hash((id(self.frame), self.name))

    def record_undo(self, trail: Trail) -> None:
        """Запоминает в журнале восстановление обычной привязки или ссылки на узел."""
        had_value = self.name in self.frame.bindings
        old_value = self.frame.bindings.get(self.name)
        old_state = self.frame.logical.get(self.name)

        def restore():
            """Восстанавливает сохранённую привязку в исходном кадре."""
            self.frame.bindings.pop(self.name, None)
            self.frame.logical.pop(self.name, None)
            if had_value:
                self.frame.bindings[self.name] = old_value
            if old_state is not None:
                self.frame.logical[self.name] = old_state

        trail.push_undo(restore)

    def state(self, trail: Trail, fresh: bool = False) -> LogicVar:
        """Возвращает логический узел, создавая его с записью отмены при необходимости.

        При fresh=True заменяет прежнее состояние новым неизвестным узлом.
        """
        if not fresh and self.name in self.frame.logical:
            return self.frame.logical[self.name]
        self.record_undo(trail)
        value = self.frame.bindings.pop(self.name, UNKNOWN)
        state = LogicVar(None if fresh or value is UNKNOWN else value_term(value))
        self.frame.logical[self.name] = state
        return state

    def value(self):
        """Возвращает обычное или материализованное значение, иначе UNKNOWN."""
        if self.name in self.frame.logical:
            return term_value(self.frame.logical[self.name])
        return self.frame.bindings.get(self.name, UNKNOWN)

    def assign(self, value: Value) -> None:
        """Присваивает значение, отсоединяя прежний узел; отмену не регистрирует."""
        self.frame.logical.pop(self.name, None)
        self.frame.bindings[self.name] = value

    def unassign(self) -> None:
        """Удаляет значение и ссылку на логический узел без регистрации отмены."""
        self.frame.logical.pop(self.name, None)
        self.frame.bindings.pop(self.name, None)

    def match_value(self, value: Value, trail: Trail, fresh: bool = False) -> bool:
        """Проверяет значение с учётом ограничений и записывает отмену изменений.

        При fresh=True игнорирует прежнее состояние и присваивает новое значение.
        """
        if not fresh and self.name in self.frame.logical:
            return unify(self.frame.logical[self.name], value_term(value), trail)
        current = self.value()
        if not fresh and current is not UNKNOWN:
            return current == value
        self.record_undo(trail)
        self.assign(value)
        return True


class Environment:
    def __init__(self) -> None:
        self._frames    : list[Frame]      = []
        self._constants : dict[str, Value] = {}

    def frame_depth(self) -> int:
        """Возвращает количество активных кадров."""
        return len(self._frames)

    def push_frame(
        self,
        declared: list[str],
        bindings: dict[str, Value],
        labels: dict[str, int] | None = None,
        is_prog: bool = False,
        is_function: bool = False,
    ) -> Frame:
        """Создаёт, помещает в стек и возвращает кадр с переменными и метками."""
        frame = Frame(
            declared  = set(declared),
            bindings  = dict(bindings),
            labels    = labels or {},
            is_prog   = is_prog,
            is_function = is_function,
        )
        self._frames.append(frame)
        return frame

    def pop_frame(self) -> None:
        """Снимает верхний кадр, если стек не пуст."""
        if self._frames:
            self._frames.pop()

    @contextmanager
    def frame_scope(self, frame: Frame) -> Iterator[Frame]:
        """Активирует кадр на время блока; дочерние генераторы закрываются внутри блока."""
        self._frames.append(frame)
        try:
            yield frame
        finally:
            self.pop_frame()

    @contextmanager
    def suspend_frames(self, index: int) -> Iterator[None]:
        """Скрывает кадры начиная с индекса и восстанавливает их при выходе из блока."""
        suspended = self._frames[index:]
        del self._frames[index:]
        try:
            yield
        finally:
            self._frames.extend(suspended)

    def get_local(self, name: str) -> Value:
        """Читает значение ближайшей переменной; отсутствие значения — ошибка."""
        value = self.resolve_local(name).value()
        if value is UNKNOWN:
            raise PlannerRuntimeError(f"Переменная '{name}' описана, но не имеет значения")
        return value

    def resolve_local(self, name: str) -> VariableRef:
        """Находит адрес ближайшего объявления переменной или сообщает об ошибке."""
        for frame in reversed(self._frames):
            if name in frame.declared:
                return VariableRef(frame, name)
        raise PlannerRuntimeError(f"Переменная '{name}' не описана")

    def set_local(self, name: str, value: Value) -> None:
        """Переприсваивает ближайшую переменную, отсоединяя её прежнее состояние."""
        for frame in reversed(self._frames):
            if name in frame.declared:
                VariableRef(frame, name).assign(value)
                return
        raise PlannerRuntimeError(
            f"Попытка присвоить необъявленной переменной '{name}'"
        )

    def is_bound(self, name: str) -> bool:
        """Проверяет наличие объявления переменной независимо от её значения."""
        return any(name in f.declared for f in self._frames)

    def has_value(self, name: str) -> bool:
        """Проверяет, есть ли у ближайшей переменной полностью определённое значение."""
        for frame in reversed(self._frames):
            if name in frame.declared:
                return VariableRef(frame, name).value() is not UNKNOWN
        return False

    def unassign(self, name: str) -> None:
        """Снимает значение и логическое состояние ближайшей объявленной переменной."""
        for frame in reversed(self._frames):
            if name in frame.declared:
                VariableRef(frame, name).unassign()
                return
        raise PlannerRuntimeError(f"UNASSIGN: переменная '{name}' не описана")

    def get_constant(self, name: str) -> Value:
        """Читает значение константы или сообщает, что она не определена."""
        if not self.has_constant(name):
            raise PlannerRuntimeError(f"Константа '{name}' не определена")
        return self._constants[name]

    def set_constant(self, name: str, value: Value) -> None:
        """Создаёт или заменяет значение константы без регистрации отмены."""
        self._constants[name] = value

    def has_constant(self, name: str) -> bool:
        """Проверяет наличие константы в общем хранилище окружения."""
        return name in self._constants
