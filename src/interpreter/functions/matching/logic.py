from contextlib import closing

from src.interpreter.control_flow import ControlRequest, eval_in_frame
from src.interpreter.env import Frame
from src.interpreter.errors import PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterMatcher, MatchStream
from src.interpreter.functions.matching.core import match_pairs
from src.parser.ast.nodes import IdentNode, LListNode


class NonMatcher(InterpreterMatcher):
    name = "NON"
    signature = ArgumentSchema.fsubr("pattern", rest="patterns")

    def match(self, expr, args) -> MatchStream:
        interp = self.interpreter
        mark = interp._trail.mark()
        with closing(interp.match_results(args[0], expr)) as choices:
            for item in choices:
                if isinstance(item, ControlRequest):
                    yield item
                else:
                    break
            else:
                return
        interp._trail.undo_to(mark)
        yield not item


def match_all(args, expr, interp) -> MatchStream:
    yield from match_pairs(args, [expr] * len(args), interp)


class EtMatcher(InterpreterMatcher):
    name = "ET"
    signature = ArgumentSchema.fsubr(rest="patterns")

    def match(self, expr, args) -> MatchStream:
        interp = self.interpreter
        yield from match_all(args, expr, interp)


class SameMatcher(InterpreterMatcher):
    name = "SAME"
    signature = ArgumentSchema.fsubr("variables", rest="patterns")

    def match(self, expr, args) -> MatchStream:
        interp = self.interpreter
        vars_node = args[0]
        pat_args = args[1:]
        if not isinstance(vars_node, LListNode):
            raise PlannerRuntimeError("SAME: первый аргумент — список переменных")
        local_names = [
            n.name for n in vars_node.elements
            if isinstance(n, IdentNode)
        ]
        frame = Frame(declared=set(local_names))
        yield from eval_in_frame(interp.env, frame, lambda _: match_all(pat_args, expr, interp))


class AutMatcher(InterpreterMatcher):
    name = "AUT"
    signature = ArgumentSchema.fsubr(rest="patterns")

    def match(self, expr, args) -> MatchStream:
        interp = self.interpreter
        for pat in args:
            with closing(interp.match_results(pat, expr)) as choices:
                for item in choices:
                    if item is False:
                        break
                    yield item
                else:
                    return
        yield False


class WhenMatcher(InterpreterMatcher):
    name = "WHEN"
    signature = ArgumentSchema.fsubr(rest="patterns")

    def match(self, expr, args) -> MatchStream:
        interp = self.interpreter
        for clause_node in args:
            if not isinstance(clause_node, LListNode) or not clause_node.elements:
                raise PlannerRuntimeError("WHEN: клауза должна быть списком")
            cond_pat = clause_node.elements[0]
            body_pats = clause_node.elements[1:]
            with closing(interp.match_results(cond_pat, expr)) as choices:
                for item in choices:
                    if item is False:
                        break
                    if isinstance(item, ControlRequest):
                        yield item
                    else:
                        yield from match_all(body_pats, expr, interp)
                else:
                    return
        yield False


def register(interp) -> None:
    for matcher in (NonMatcher, EtMatcher, SameMatcher, AutMatcher, WhenMatcher):
        interp.register(matcher(interp))
