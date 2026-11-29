from contextlib import closing

from src.interpreter.control_flow import ControlRequest, EvalStream
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.values import NIL, _is_true
from src.parser.ast.nodes import LListNode


class Cond(InterpreterFunction):
    name = "COND"
    signature = ArgumentSchema.fsubr(rest="clauses")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        if not args:
            yield NIL
            return
        clause_node = args[0]
        if not isinstance(clause_node, LListNode) or not clause_node.elements:
            raise PlannerRuntimeError("COND: клауза должна быть непустым списком")
        condition, *body = clause_node.elements
        with closing(interp.evaluate(condition)) as choices:
            for item in choices:
                if isinstance(item, ControlRequest):
                    yield item
                elif not _is_true(item):
                    yield from self.execute(args[1:])
                elif body:
                    yield from interp.evaluate_body(body)
                else:
                    yield item


def register(interp) -> None:
    interp.register(Cond(interp))
