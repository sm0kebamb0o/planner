from contextlib import closing

from src.interpreter.control_flow import ControlRequest, EvalStream
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.parser.ast.nodes import IdentNode, LListNode


class Prog(InterpreterFunction):
    name = "PROG"
    signature = ArgumentSchema.fsubr("variables", rest="body")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter

        var_list_node = args[0]
        body_nodes = args[1:]

        if not isinstance(var_list_node, LListNode):
            raise PlannerRuntimeError("PROG: первый аргумент должен быть L-списком переменных")

        labels = {}
        for i, node in enumerate(body_nodes):
            if isinstance(node, IdentNode):
                labels[node.name] = i

        with closing(interp.initial_bindings(var_list_node.elements, self.name)) as initializers:
            for item in initializers:
                if isinstance(item, ControlRequest):
                    yield item
                else:
                    names, bindings = item
                    yield from interp.evaluate_prog(names, bindings, labels, body_nodes)


def register(interp) -> None:
    interp.register(Prog(interp))
