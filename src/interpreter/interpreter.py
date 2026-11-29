from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import closing
from copy import deepcopy
from typing import Never

from src.interpreter import functions
from src.interpreter.control_flow import (
    ControlExhausted, ControlRequest, EvalStream, GoRequest, ReturnRequest, eval_in_frame, guard_effects,
)
from src.interpreter.database import Database
from src.interpreter.env import Environment, Frame
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.functions.arguments import LIST_ELEMENTS, ArgumentContext, ArgumentMode, ArgumentSchema
from src.interpreter.functions.base import (
    ArgumentStream, EffectPolicy, InterpreterFunction, InterpreterMatcher, MatchStream, MatchTask,
)
from src.interpreter.functions.database.search import search_records
from src.interpreter.functions.matching.core import (
    _is_segmented, match_bt, match_list_patterns, pattern_results, successful_matches,
)
from src.interpreter.functions.matching.t_patterns import ScopedTPattern, match_t
from src.interpreter.functions.theorems.selection import call_fact_theorems
from src.interpreter.functions.utils import as_ident
from src.interpreter.signals import PlannerFailure
from src.interpreter.theorems import Theorem, TheoremType
from src.interpreter.trail import Trail
from src.interpreter.values import BracketKind, NIL, PlannerList, ScaleValue, Value, segment_value
from src.parser.ast.nodes import (
    CallNode, FloatNode, FormNode, IdentNode, IntNode, LListNode, ProgramNode, ScaleNode, VarMode, VarRefNode,
)


type InitialBindingsStream = Generator[tuple[tuple[str, ...], dict[str, Value]] | ControlRequest]


def _forward_call_results(gen: EvalStream, segmented: bool) -> EvalStream:
    try:
        for item in gen:
            if isinstance(item, ControlRequest):
                yield item
            elif segmented:
                yield PlannerList(elements=segment_value(item), kind=BracketKind.ROUND)
            else:
                yield item
    finally:
        gen.close()


class PlannerInterpreter:
    def __init__(self) -> None:
        self.env = Environment()
        self._functions: dict[str, InterpreterFunction] = {}
        self._theorems: dict[str, Theorem] = {}
        self._float_digits = 6
        self._trail = Trail()
        self.database = Database()
        self._last_failure: Value = NIL
        self._builtins: dict[str, InterpreterFunction] = {}
        self._matchers: dict[str, InterpreterMatcher] = {}
        functions.register_all(self)

    # ------------------------------------------------------------------
    # Регистрация и определение обработчиков
    # ------------------------------------------------------------------

    def register(self, handler: InterpreterFunction | InterpreterMatcher) -> None:
        """Регистрирует встроенный обработчик под его именем и псевдонимами."""
        if handler.interpreter is not self:
            raise ValueError("Обработчик принадлежит другому интерпретатору")
        registry = self._matchers if isinstance(handler, InterpreterMatcher) else self._builtins
        names = (handler.name, *handler.aliases)
        if len(set(names)) != len(names) or any(name in registry for name in names):
            raise ValueError(f"Обработчик '{handler.name}' уже зарегистрирован")
        for name in names:
            registry[name] = handler

    def define(self, handler: InterpreterFunction | InterpreterMatcher) -> None:
        """Добавляет или переопределяет пользовательскую функцию или сопоставитель.

        DEFINE допускает переопределение. Вызов встроенной функции имеет приоритет.
        """
        if handler.interpreter is not self:
            raise ValueError("Обработчик принадлежит другому интерпретатору")
        registry = self._matchers if isinstance(handler, InterpreterMatcher) else self._functions
        registry[handler.name] = handler

    # ------------------------------------------------------------------
    # Вызов функций
    # ------------------------------------------------------------------

    def call(self, name: str, raw_args: list[FormNode], *, segmented: bool = False) -> EvalStream:
        """Разрешает имя функции и выдаёт результаты языкового вызова.

        Вызов по языковому имени в том же контексте, что и вызов из AST.
        """
        function = self._builtins.get(name) or self._functions.get(name)
        if function is None:
            raise PlannerRuntimeError(f"Неизвестная функция: '{name}'")
        try:
            yield from _forward_call_results(self.invoke(function, raw_args), segmented)
        except ControlExhausted:
            return

    def invoke(self, function: InterpreterFunction, raw_args: list[FormNode]) -> EvalStream:
        """Выполняет обработчик для каждого подготовленного набора аргументов."""
        arguments = function.get_arguments(raw_args)
        if function.effects == EffectPolicy.CALL:
            arguments = guard_effects(arguments, self._trail)
        try:
            for args in arguments:
                if isinstance(args, ControlRequest):
                    yield args
                    continue
                yield from self._invoke_prepared(function, args)
        except ControlExhausted:
            raise
        except PlannerFailure as failure:
            if failure.target is not None:
                raise
            self._last_failure = failure.message if failure.message is not None else NIL
        finally:
            arguments.close()

    def _invoke_prepared(self, function: InterpreterFunction, args: tuple) -> EvalStream:
        try:
            gen = function.execute(args)
            if function.effects == EffectPolicy.CALL:
                yield from guard_effects(gen, self._trail)
            else:
                try:
                    yield from gen
                finally:
                    gen.close()
        except ControlExhausted:
            raise
        except PlannerFailure as failure:
            if failure.target is not None:
                raise
            self._last_failure = failure.message if failure.message is not None else NIL

    # ------------------------------------------------------------------
    # Подготовка аргументов
    # ------------------------------------------------------------------

    def evaluate_arguments(self, nodes) -> ArgumentStream:
        """Перебирает наборы значений для последовательности выражений."""
        yield from self._bind_argument_values(LIST_ELEMENTS, nodes)

    def bind_arguments(
        self, name: str, schema: ArgumentSchema, nodes: list[FormNode],
    ) -> ArgumentStream:
        """Подготавливает и проверяет наборы аргументов по схеме обработчика."""
        if schema.early_arity:
            schema.check_arity(name, nodes)
        gen = self._bind_argument_values(schema, nodes)
        try:
            for values in gen:
                if isinstance(values, ControlRequest):
                    yield values
                    continue
                yield schema.validate(values, ArgumentContext(name, self._float_digits))
        finally:
            gen.close()

    def _bind_argument_values(
        self,
        schema: ArgumentSchema,
        nodes: list[FormNode],
        index: int = 0,
        values: tuple[FormNode | Value, ...] = (),
    ) -> ArgumentStream:
        # Последовательности RAW (например, тело PROG) не создают точек выбора.
        start = index
        while index < len(nodes) and schema.get_argument(index).mode == ArgumentMode.RAW:
            index += 1
        if index != start:
            values += tuple(nodes[start:index])
        if index == len(nodes):
            yield values
            return
        gen = self.evaluate(nodes[index])
        try:
            for item in gen:
                if isinstance(item, ControlRequest):
                    yield item
                    continue
                yield from self._bind_argument_values(schema, nodes, index + 1, values + (item,))
        finally:
            gen.close()

    # ------------------------------------------------------------------
    # Сопоставление образцов и вызов сопоставителей
    # ------------------------------------------------------------------

    def match(self, pattern: FormNode, value: Value) -> MatchTask:
        """Принимает первый булев результат сопоставления."""
        return (yield from match_bt(pattern, value, self))

    def match_results(self, pattern: FormNode, value: Value) -> MatchStream:
        """Перебирает результаты сопоставления значения с образцом."""
        yield from successful_matches(pattern_results(pattern, value, self), self)

    def match_list(self, patterns: list[FormNode], items: list[Value]) -> MatchStream:
        """Сопоставляет последовательность образцов с элементами списка."""
        yield from match_list_patterns(patterns, items, self)

    def match_call(self, pattern: CallNode, subject: Value, *, allow_function: bool) -> MatchStream:
        """Выполняет сопоставитель или проверяет результат вызова, если это разрешено."""
        if not isinstance(pattern.head, IdentNode):
            yield False
            return
        if not pattern.head.name and not pattern.args:
            yield True
            return
        matcher = self._matchers.get(pattern.head.name)
        if matcher is not None:
            with closing(matcher.get_arguments(pattern.args)) as arguments:
                for args in arguments:
                    if isinstance(args, ControlRequest):
                        yield args
                    else:
                        yield from guard_effects(matcher.match(subject, args), self._trail)
        elif allow_function:
            with closing(self.evaluate(pattern)) as values:
                for item in values:
                    yield item if isinstance(item, ControlRequest) else item == subject
        else:
            yield False

    def match_t(self, goal: ScopedTPattern, head: ScopedTPattern) -> bool:
        """Сопоставляет цель с заголовком теоремы с учётом их областей видимости."""
        return match_t(goal, head, self._trail)

    # ------------------------------------------------------------------
    # Проверка свойств
    # ------------------------------------------------------------------

    def test_properties(
        self, read_properties: Callable[[], dict[str, Value] | None], patterns: list[FormNode],
    ) -> MatchStream:
        """Сопоставляет значения свойств с образцами из TEST."""
        yield from successful_matches(self._test_pairs(read_properties, patterns), self)

    def _test_pairs(self, read_properties, patterns) -> MatchStream:
        if not patterns:
            yield True
            return
        name_node, pattern, *rest = patterns
        with closing(self.evaluate(name_node)) as names:
            for item in names:
                if isinstance(item, ControlRequest):
                    yield item
                    continue
                name = as_ident(item, float_digits=self._float_digits)
                if _is_segmented(pattern):
                    raise PlannerRuntimeError("TEST: требуется простой образец")
                properties = read_properties()
                if properties is None:
                    yield False
                    continue
                with closing(self.match_results(pattern, deepcopy(properties.get(name, NIL)))) as matches:
                    for result in matches:
                        if isinstance(result, ControlRequest) or not result:
                            yield result
                        else:
                            yield from self._test_pairs(read_properties, rest)

    # ------------------------------------------------------------------
    # Поиск в базе данных и применение теорем к фактам
    # ------------------------------------------------------------------

    def resolve_pattern(self, node: FormNode) -> LListNode:
        """Получает L-список образца напрямую или из локальной переменной."""
        if isinstance(node, VarRefNode) and node.mode == VarMode.READ and not node.segmented:
            node = codec.value_to_pattern(self.env.get_local(node.name))
        if not isinstance(node, LListNode):
            raise PlannerRuntimeError("Поиск: образец должен быть L-списком или .переменной")
        return node

    def search(
        self, pattern: LListNode, tests: list[FormNode], first_only: bool = False,
    ) -> EvalStream:
        """Выдаёт подходящие утверждения базы или останавливается на первом совпадении.

        Поиск для вложенных вычислений; ControlExhausted передаётся вызывающему.
        """
        yield from search_records(pattern, tests, self, first_only=first_only)

    def fact_theorems(
        self, fact: PlannerList, recommendation: FormNode, kind: TheoremType, name: str,
    ) -> EvalStream:
        """Выполняет применимые к факту теоремы по заданной рекомендации."""
        yield from call_fact_theorems(fact, recommendation, self, kind, name)

    # ------------------------------------------------------------------
    # Запуск программы
    # ------------------------------------------------------------------

    def run(self, program: ProgramNode) -> None:
        """Выполняет программу с отдельной базой данных на каждый запуск."""
        self._trail.discard_to(0)
        self.database = Database()
        try:
            self._run_program(program)
        finally:
            self._trail.discard_to(0)
            self.database = Database()

    def _run_program(self, program: ProgramNode) -> None:
        for form in program.forms:
            print(codec.repr_form(form))
            try:
                val = self.eval_form(form)
                print(codec.repr_value(val, self._float_digits))
            except PlannerFailure as f:
                msg = f.message if f.message else NIL
                self._last_failure = msg
                print(f"=НЕУСПЕХ= {codec.repr_value(msg, self._float_digits)}")

    # ------------------------------------------------------------------
    # Вычисление форм и последовательностей
    # ------------------------------------------------------------------

    def eval_form(self, node: FormNode) -> Value:
        """Принимает первый результат формы и закрывает её поток."""
        gen = self.evaluate(node)
        try:
            item = next(gen)
            if isinstance(item, ControlRequest):
                raise PlannerRuntimeError("Управляющий запрос достиг границы вычисления")
            return item
        except StopIteration:
            raise PlannerFailure(message=self._last_failure or NIL)
        finally:
            gen.close()

    def _eval_llist(self, node: LListNode) -> EvalStream:
        elements = []
        for elem in node.elements:
            if isinstance(elem, VarRefNode) and elem.segmented and elem.mode == VarMode.ASSIGN:
                raise PlannerRuntimeError("!*X в списке недопустимо")
            # При вычислении списка <> ничего не добавляет.
            # В образце <> сопоставляется с сегментом любой длины.
            if (
                isinstance(elem, CallNode) and elem.segmented and not elem.args
                and isinstance(elem.head, IdentNode) and not elem.head.name
            ):
                continue
            elements.append(elem)
        gen = self.evaluate_arguments(elements)
        try:
            for values in gen:
                if isinstance(values, ControlRequest):
                    yield values
                    continue
                result = []
                for elem, value in zip(elements, values):
                    if isinstance(elem, (VarRefNode, CallNode)) and elem.segmented:
                        result.extend(segment_value(value))
                    else:
                        result.append(value)
                yield PlannerList(elements=result, kind=BracketKind.ROUND)
        finally:
            gen.close()

    def evaluate(self, node: FormNode) -> EvalStream:
        """Вычисляет узел AST и выдаёт результаты и управляющие запросы."""
        if isinstance(node, CallNode):
            if isinstance(node.head, IdentNode):
                yield from self.call(node.head.name, node.args, segmented=node.segmented)
                return
            head_gen = self.evaluate(node.head)
            try:
                for fn_name in head_gen:
                    if not isinstance(fn_name, str):
                        raise PlannerRuntimeError(
                            f"Голова вызова должна вычисляться в идентификатор, "
                            f"получено: {codec.repr_value(fn_name, self._float_digits)!r}"
                        )
                    yield from self.call(fn_name, node.args, segmented=node.segmented)
            finally:
                head_gen.close()
            return

        if isinstance(node, IdentNode):
            yield node.name
            return

        if isinstance(node, IntNode):
            yield node.value
            return

        if isinstance(node, FloatNode):
            yield node.value
            return

        if isinstance(node, ScaleNode):
            yield ScaleValue(bits=node.bits, source=node.source)
            return

        if isinstance(node, VarRefNode):
            if node.mode == VarMode.READ:
                val = self.env.get_local(node.name)
            elif node.mode == VarMode.CONST:
                val = self.env.get_constant(node.name)
            elif node.mode == VarMode.ASSIGN:
                raise PlannerRuntimeError(
                    f"*{node.name}: обращение с префиксом * используется для записи значения"
                )
            else:
                raise PlannerRuntimeError(
                    f"Неизвестный режим переменной: {node.mode}"
                )
            if node.segmented:
                yield PlannerList(elements=segment_value(val), kind=BracketKind.ROUND)
            else:
                yield val
            return

        if isinstance(node, LListNode):
            yield from self._eval_llist(node)
            return

        raise PlannerRuntimeError(f"Неизвестный тип узла: {type(node)}")

    def evaluate_body(self, nodes: Sequence[FormNode]) -> EvalStream:
        """Перебирает результаты последовательности форм слева направо."""
        if not nodes:
            yield NIL
            return
        gen = self.evaluate(nodes[0])
        try:
            for item in gen:
                if isinstance(item, ControlRequest):
                    yield item
                    continue
                if len(nodes) == 1:
                    yield item
                else:
                    yield from self.evaluate_body(nodes[1:])
        finally:
            gen.close()

    # ------------------------------------------------------------------
    # Локальные кадры и выполнение PROG
    # ------------------------------------------------------------------

    def initial_bindings(self, declarations: Sequence[FormNode], name: str) -> InitialBindingsStream:
        """
        Перебирает наборы начальных привязок в области вызывающей формы.
        Инициализаторы вычисляются слева направо
        """
        def bind(
            index: int, names: tuple[str, ...], bindings: dict[str, Value],
        ) -> InitialBindingsStream:
            if index == len(declarations):
                yield names, bindings
                return
            decl = declarations[index]
            if isinstance(decl, IdentNode):
                yield from bind(index + 1, (*names, decl.name), bindings)
            elif isinstance(decl, LListNode) and len(decl.elements) == 2:
                variable, initial = decl.elements
                if not isinstance(variable, IdentNode):
                    raise PlannerRuntimeError(f"{name}: имя переменной должно быть идентификатором")
                with closing(self.evaluate(initial)) as choices:
                    for item in choices:
                        if isinstance(item, ControlRequest):
                            yield item
                        else:
                            yield from bind(index + 1, (*names, variable.name),
                                            {**bindings, variable.name: item})
            elif name == "FIND":
                yield from bind(index + 1, names, bindings)
            else:
                raise PlannerRuntimeError(f"{name}: неверное объявление переменной: {decl!r}")

        yield from bind(0, (), {})

    def evaluate_prog(
        self,
        declared_names: Sequence[str],
        init_bindings: dict[str, Value],
        labels: dict[str, int],
        body_nodes: Sequence[FormNode],
    ) -> EvalStream:
        """Выполняет тело PROG в новом кадре с локальными переменными и метками."""
        frame = Frame(
            declared=set(declared_names), bindings=dict(init_bindings),
            labels=labels or {}, is_prog=True,
        )
        yield from eval_in_frame(
            self.env, frame,
            lambda active: self.evaluate_prog_body(active, body_nodes, 0, NIL),
        )

    def evaluate_prog_body(
        self,
        frame: Frame,
        body_nodes: Sequence[FormNode],
        index: int,
        last_val: Value,
    ) -> EvalStream:
        """Продолжает PROG с указанной формы и обрабатывает переходы своего кадра."""
        while index < len(body_nodes):
            node = body_nodes[index]
            if not (isinstance(node, IdentNode) and node.name in frame.labels):
                break
            index += 1
        if index == len(body_nodes):
            yield last_val
            return

        gen = self.evaluate(body_nodes[index])
        try:
            for item in gen:
                if isinstance(item, ControlRequest):
                    if item.target is not frame:
                        yield item
                    elif isinstance(item, GoRequest):
                        yield from self.evaluate_prog_body(frame, body_nodes, item.index, last_val)
                    elif isinstance(item, ReturnRequest):
                        yield item.value
                    else:
                        raise PlannerRuntimeError("Неизвестный управляющий запрос")
                else:
                    yield from self.evaluate_prog_body(frame, body_nodes, index + 1, item)
        except PlannerFailure as failure:
            if failure.target is not None:
                raise
        finally:
            gen.close()

    # ------------------------------------------------------------------
    # Неуспех, присваивание и журнал отмены
    # ------------------------------------------------------------------

    def fail(self, message: Value, target: str | None = None) -> Never:
        """Запоминает сообщение и возбуждает сигнал неуспеха с указанной целью."""
        self._last_failure = message
        raise PlannerFailure(message=message, target=target)

    def assign_local(self, name: str, value: Value) -> EvalStream:
        """Записывает локальное значение с возможностью отката и выдаёт его."""
        self._record_undo_local(name)
        self.env.set_local(name, value)
        yield value

    def _record_undo_local(self, name: str) -> None:
        if self.env.is_bound(name):
            self.env.resolve_local(name).record_undo(self._trail)
            return
        # Переменная нигде не описана
        self._trail.push_undo(lambda: None)

    def _record_undo_constant(self, name: str) -> None:
        if self.env.has_constant(name):
            old = self.env.get_constant(name)
            self._trail.push_undo(
                lambda n=name, o=old: self.env.set_constant(n, o)
            )
        else:
            self._trail.push_undo(
                lambda n=name: self.env._constants.pop(n, None)
            )
