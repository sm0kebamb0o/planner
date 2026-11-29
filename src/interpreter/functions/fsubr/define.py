from src.interpreter.control_flow import EvalStream
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.functions.spec import PlannerFunction, PlannerMatcher, parse_param_spec
from src.interpreter.functions.theorems.definition import define_theorem
from src.interpreter.theorems import TheoremType
from src.parser.ast.nodes import IdentNode, LListNode


class Define(InterpreterFunction):
    name = "DEFINE"
    signature = ArgumentSchema.fsubr("name", "definition", optional=("properties",))
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        fn_name_node = args[0]
        if not isinstance(fn_name_node, IdentNode):
            raise PlannerRuntimeError("DEFINE: первый аргумент должен быть идентификатором")
        fn_name = fn_name_node.name

        lambda_node = args[1]
        if (isinstance(lambda_node, LListNode) and lambda_node.elements
                and isinstance(lambda_node.elements[0], IdentNode)
                and lambda_node.elements[0].name in TheoremType.__members__):
            theorem = define_theorem(fn_name, lambda_node,
                                     args[2] if len(args) == 3 else None)
            interp._theorems[fn_name] = theorem
            yield fn_name
            return
        if len(args) != 2:
            raise PlannerRuntimeError("DEFINE: свойства допускаются только у теорем")
        if not isinstance(lambda_node, LListNode) or len(lambda_node.elements) != 3:
            raise PlannerRuntimeError("DEFINE: второй аргумент должен быть (LAMBDA/KAPPA var body)")

        keyword, var_node, body_node = lambda_node.elements
        if not isinstance(keyword, IdentNode) or keyword.name not in ("LAMBDA", "KAPPA"):
            raise PlannerRuntimeError("DEFINE: ожидается ключевое слово LAMBDA или KAPPA")

        params = parse_param_spec(var_node)

        handler = PlannerFunction if keyword.name == "LAMBDA" else PlannerMatcher
        interp.define(handler(interp, fn_name, params, body_node))
        yield fn_name


def register(interp) -> None:
    interp.register(Define(interp))
