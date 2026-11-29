from contextlib import closing

from src.interpreter.control_flow import ControlRequest, EvalStream, eval_in_frame
from src.interpreter.env import Frame
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.values import NIL, PlannerList, _is_true
from src.parser.ast.nodes import IdentNode


class Do(InterpreterFunction):
    name = "DO"
    signature = ArgumentSchema.fsubr(rest="body")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        yield from interp.evaluate_prog([], {}, {}, args)


class Loop(InterpreterFunction):
    name = "LOOP"
    signature = ArgumentSchema.fsubr("variable", "list", rest="body")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        param_node = args[0]
        if not isinstance(param_node, IdentNode):
            raise PlannerRuntimeError("LOOP: первый аргумент должен быть именем переменной")
        param_name = param_node.name
        body_nodes = args[2:]
        with closing(interp.evaluate(args[1])) as choices:
            for items in choices:
                if isinstance(items, ControlRequest):
                    yield items
                elif isinstance(items, PlannerList):
                    yield from _loop_values(interp, param_name, items.elements, body_nodes)
                else:
                    raise PlannerRuntimeError("LOOP: второй аргумент должен быть списком")


def _loop_values(interp, name, values, body):
    if not values:
        yield NIL
        return

    def iterate(index):
        mark = interp._trail.mark()
        interp._record_undo_local(name)
        interp.env.set_local(name, values[index])
        with closing(interp.evaluate_body(body)) as choices:
            for item in choices:
                if isinstance(item, ControlRequest) or index + 1 == len(values):
                    yield item
                else:
                    yield from iterate(index + 1)
        interp._trail.undo_to(mark)

    frame = Frame(declared={name})
    yield from eval_in_frame(interp.env, frame, lambda _: iterate(0))


class For(InterpreterFunction):
    name = "FOR"
    signature = ArgumentSchema.fsubr("variable", "limit", rest="body")

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        param, limit, *body = args
        if not isinstance(param, IdentNode):
            raise PlannerRuntimeError("FOR: первый аргумент должен быть именем переменной")
        with closing(interp.evaluate(limit)) as choices:
            for value in choices:
                if isinstance(value, ControlRequest):
                    yield value
                elif isinstance(value, (int, float)):
                    yield from _loop_values(interp, param.name, range(1, round(value) + 1), body)
                else:
                    raise PlannerRuntimeError("FOR: второй аргумент должен быть числом")


class While(InterpreterFunction):
    name = "WHILE"
    signature = ArgumentSchema.fsubr("condition", rest="body")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        with closing(interp.evaluate(args[0])) as conditions:
            for condition in conditions:
                if isinstance(condition, ControlRequest):
                    yield condition
                elif not _is_true(condition):
                    yield NIL
                else:
                    with closing(interp.evaluate_body(args[1:])) as body:
                        for item in body:
                            if isinstance(item, ControlRequest):
                                yield item
                            else:
                                yield from self.execute(args)


class Until(InterpreterFunction):
    name = "UNTIL"
    signature = ArgumentSchema.fsubr("first", rest="forms")
    effects = EffectPolicy.CUSTOM

    def execute(self, args: tuple) -> EvalStream:
        interp = self.interpreter
        with closing(interp.evaluate_body(args)) as conditions:
            for condition in conditions:
                if isinstance(condition, ControlRequest):
                    yield condition
                elif _is_true(condition):
                    yield NIL
                else:
                    yield from self.execute(args)


def register(interp) -> None:
    interp.register(Do(interp))
    interp.register(Loop(interp))
    interp.register(For(interp))
    interp.register(While(interp))
    interp.register(Until(interp))
