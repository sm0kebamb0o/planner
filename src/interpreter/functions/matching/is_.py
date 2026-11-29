from contextlib import closing

from src.interpreter.control_flow import ControlRequest, EvalStream
from src.interpreter.functions.arguments import Argument, ArgumentMode, ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.values import NIL, T


class Is(InterpreterFunction):
    name = "IS"
    signature = ArgumentSchema(positional=(
        Argument("pattern", mode=ArgumentMode.RAW),
        Argument("expression"),
    ), early_arity=True)

    def execute(self, args: tuple) -> EvalStream:
        pattern, subject = args
        with closing(self.interpreter.match_results(pattern, subject)) as matches:
            for item in matches:
                if isinstance(item, ControlRequest):
                    yield item
                else:
                    yield T if item else NIL
