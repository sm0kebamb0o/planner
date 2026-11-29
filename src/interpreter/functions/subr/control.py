from src.interpreter.control_flow import ControlRequest, EvalStream, GoRequest, ReturnRequest
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction
from src.interpreter.values import NIL


def _emit_control(request: ControlRequest, interp) -> EvalStream:
    # Временно снимаем вложенные кадры на время выполнения продолжения владельца.
    # Сравниваем объекты: содержимое разных кадров может совпадать.
    index = next(i for i, frame in enumerate(interp.env._frames)
                 if frame is request.target)
    with interp.env.suspend_frames(index + 1):
        yield request


class Go(InterpreterFunction):
    name = "GO"
    signature = ArgumentSchema.subr("label")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        label = args[0]
        if not isinstance(label, str):
            raise PlannerRuntimeError("GO: аргумент должен быть идентификатором")
        for frame in reversed(interp.env._frames):
            if label in frame.labels:
                yield from _emit_control(GoRequest(frame, frame.labels[label]), interp)
                return
            if frame.is_function:
                raise PlannerRuntimeError(
                    f"GO: метка '{label}' не определена (выход за границу LAMBDA)"
                )
        raise PlannerRuntimeError(f"GO: метка '{label}' не определена")


def _return_from_prog(value, interp) -> EvalStream:
    for frame in reversed(interp.env._frames):
        if frame.is_prog:
            yield from _emit_control(ReturnRequest(frame, value), interp)
            return
    raise PlannerRuntimeError("RETURN: нет объемлющего PROG или DO")


class Return(InterpreterFunction):
    name = "RETURN"
    signature = ArgumentSchema.subr("value")

    def execute(self, args: tuple) -> EvalStream:
        yield from _return_from_prog(args[0], self.interpreter)


class Exit(InterpreterFunction):
    name = "EXIT"
    signature = ArgumentSchema.subr(rest="arguments")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        value = args[0] if args else NIL
        yield from _return_from_prog(value, interp)


def register(interp) -> None:
    interp.register(Go(interp))
    interp.register(Return(interp))
    interp.register(Exit(interp))
