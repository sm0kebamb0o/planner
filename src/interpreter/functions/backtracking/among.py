from src.interpreter.control_flow import ControlRequest, EvalStream
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.values import PlannerList


class Among(InterpreterFunction):
    name = "AMONG"
    signature = ArgumentSchema.fsubr("list", rest="unused")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter

        gen = interp.evaluate(args[0])
        try:
            for lst in gen:
                if isinstance(lst, ControlRequest):
                    yield lst
                    continue
                if not isinstance(lst, PlannerList) or not lst.elements:
                    interp._last_failure = "AMONG"
                    continue

                for elem in lst.elements:
                    mark = interp._trail.mark()
                    yield elem
                    interp._trail.undo_to(mark)

        finally:
            gen.close()


def register(interp) -> None:
    interp.register(Among(interp))
