from contextlib import closing
import operator

from src.interpreter.control_flow import ControlRequest
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterMatcher, MatchStream


class NumericMatcher(InterpreterMatcher):
    signature = ArgumentSchema.fsubr(rest="arguments")

    def __init__(self, interpreter, name, compare):
        super().__init__(interpreter)
        self.name = name
        self.compare = compare

    def match(self, subject, raw_args) -> MatchStream:
        if not raw_args or not isinstance(subject, (int, float)):
            yield False
            return
        with closing(self.interpreter.evaluate(raw_args[0])) as thresholds:
            for item in thresholds:
                if isinstance(item, ControlRequest):
                    yield item
                else:
                    yield isinstance(item, (int, float)) and self.compare(subject, item)


def register(interp) -> None:
    for name, compare in (("LT", operator.lt), ("LE", operator.le),
                          ("GT", operator.gt), ("GE", operator.ge)):
        interp.register(NumericMatcher(interp, name, compare))
