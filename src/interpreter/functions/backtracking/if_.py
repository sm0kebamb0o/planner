from contextlib import closing
from dataclasses import dataclass

from src.interpreter.values import NIL
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.control_flow import ControlRequest, EvalStream, guard_effects
from src.parser.ast.nodes import LListNode
from src.interpreter.functions.arguments import ArgumentContext, ArgumentMode, ArgumentSchema, Rest
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction


@dataclass(frozen=True)
class Clause:
    """Отложенная проверка: IF не рассматривает недостигнутые клаузы."""

    node: object
    function_name: str

    def forms(self) -> list:
        if not isinstance(self.node, LListNode) or not self.node.elements:
            raise PlannerRuntimeError(f"{self.function_name}: клауза должна быть непустым списком")
        return self.node.elements


def clause(value: object, context: ArgumentContext) -> Clause:
    return Clause(value, context.function_name)


class If(InterpreterFunction):
    name = "IF"
    signature = ArgumentSchema(
        rest=Rest("clauses", mode=ArgumentMode.RAW, validator=clause),
        early_arity=True,
    )
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        for clause in args:
            reached = False
            with closing(guard_effects(self._clause(clause.forms()), interp._trail)) as results:
                for item in results:
                    reached = True
                    yield item
            if reached:
                return
        yield NIL

    def _clause(self, forms) -> EvalStream:
        interp = self.interpreter
        condition, *body = forms
        mark = interp._trail.mark()
        with closing(interp.evaluate(condition)) as choices:
            for item in choices:
                if isinstance(item, ControlRequest):
                    yield item
                    continue
                # IF фиксирует эффекты каждого успешного условия до запуска тела.
                interp._trail.discard_to(mark)
                if body:
                    yield from guard_effects(interp.evaluate_body(body), interp._trail)
                else:
                    yield item


def register(interp) -> None:
    interp.register(If(interp))
