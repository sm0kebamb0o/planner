from src.interpreter.control_flow import EvalStream
from src.interpreter.functions import codec
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.parser.ast.nodes import LListNode


class Quote(InterpreterFunction):
    name = "QUOTE"
    signature = ArgumentSchema.fsubr("form")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        yield codec.ast_to_value(args[0])


class Form(InterpreterFunction):
    name = "FORM"
    signature = ArgumentSchema.fsubr(rest="forms")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        yield from interp.evaluate(LListNode(elements=list(args)))


def register(interp) -> None:
    interp.register(Quote(interp))
    interp.register(Form(interp))
