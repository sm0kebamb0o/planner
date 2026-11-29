import unittest

from src.interpreter import PlannerFailure, PlannerInterpreter, PlannerRuntimeError
from src.interpreter.control_flow import EvalStream
from src.interpreter.functions import codec
from src.interpreter.functions.arguments import (
    Argument, ArgumentMode, ArgumentSchema, number,
)
from src.interpreter.functions.base import EffectPolicy, InterpreterFunction
from src.interpreter.functions.subr.arithmetic import Add
from src.interpreter.values import PlannerList
from src.lexer import Lexer
from src.parser import PlannerParser


def parse(source):
    return PlannerParser().parse(Lexer(source).tokenize()).forms[0]


class MixedArguments(InterpreterFunction):
    name = "MIXED"
    signature = ArgumentSchema(positional=(
        Argument("syntax", mode=ArgumentMode.RAW),
        Argument("left", validator=number),
        Argument("right", validator=number),
    ))

    def execute(self, args):
        syntax, left, right = args
        yield PlannerList([codec.ast_to_value(syntax), left, right])


class RejectOne(InterpreterFunction):
    name = "REJECTONE"
    signature = ArgumentSchema(positional=(Argument("number", validator=number),))

    def execute(self, args):
        if args[0] == 1:
            raise PlannerFailure("REJECTED")
        yield args[0]


class ExplodingAssignment(InterpreterFunction):
    name = "EXPLODING"
    signature = ArgumentSchema(positional=(Argument("value"),))

    def execute(self, args):
        yield from self.interpreter.assign_local("X", args[0])
        raise PlannerRuntimeError("EXPLODING: error after success")


class TestFunctionClasses(unittest.TestCase):
    def setUp(self):
        self.interp = PlannerInterpreter()
        self.frame = self.interp.env.push_frame(["X", "P"], {"X": "OLD", "P": 0})
        self.interp.register(MixedArguments(self.interp))

    def values(self, source):
        return list(self.interp.evaluate(parse(source)))

    def test_is_resumes_expression_and_undoes_only_the_rejected_match(self):
        stream = self.interp.evaluate(parse("[IS *X [SET P [AMONG (1 2)]]]"))
        for expected in (1, 2):
            self.assertEqual(next(stream), "T")
            self.assertEqual(self.interp.env.get_local("X"), expected)
            self.assertEqual(self.interp.env.get_local("P"), expected)
        self.assertEqual(list(stream), [])
        self.assertEqual(self.interp.env.get_local("X"), "OLD")
        self.assertEqual(self.interp.env.get_local("P"), 0)

        stream = self.interp.evaluate(parse("[IS (*X WRONG) [SET P (2 3)]]"))
        self.assertEqual(next(stream), PlannerList([]))
        self.assertEqual(self.interp.env.get_local("X"), "OLD")
        self.assertEqual(self.interp.env.get_local("P"), PlannerList([2, 3]))
        stream.close()
        self.assertEqual(self.interp.env.get_local("P"), PlannerList([2, 3]))

    def test_eager_arguments_enumerate_combinations_in_order(self):
        self.assertEqual(self.values("[+ [AMONG (1 2)] [AMONG (10 20)]]"),
                         [11, 21, 12, 22])
        self.assertEqual(self.values("[+ 1 [+ [AMONG (10 20)] 100]]"), [111, 121])

    def test_segmented_call_uses_the_same_function(self):
        self.assertEqual([value.elements for value in self.values("<+ [AMONG (1 2)] 10>")],
                         [[11], [12]])

    def test_add_preserves_left_to_right_floating_point_addition(self):
        self.assertEqual(list(Add(self.interp).execute((1e16, 1.0, -1e16))), [0.0])

    def test_set_resumes_undoes_and_accepts_on_close(self):
        for accept in (False, True):
            with self.subTest(accept=accept):
                gen = self.interp.evaluate(parse("[SET X [AMONG (1 2)]]"))
                self.assertEqual(next(gen), 1)
                self.assertEqual(self.interp.env.get_local("X"), 1)
                self.interp.eval_form(parse("[PSET P 9]"))
                if accept:
                    gen.close()
                    self.assertEqual(self.interp.env.get_local("X"), 1)
                else:
                    self.assertEqual(next(gen), 2)
                    self.assertEqual(self.interp.env.get_local("X"), 2)
                    with self.assertRaises(StopIteration):
                        next(gen)
                    self.assertEqual(self.interp.env.get_local("X"), "OLD")
                self.assertEqual(self.interp.env.get_local("P"), 9)
                self.assertEqual(self.interp.env._frames, [self.frame])
                self.assertIsNone(gen.gi_frame)

    def test_raw_argument_is_preserved_while_eager_arguments_enumerate_choices(self):
        values = self.values("[MIXED [FAIL] [ALT [SET X 1] [SET X 2]] [AMONG (10 20)]]")
        self.assertEqual([codec.repr_value(value) for value in values],
                         ["([FAIL] 1 10)", "([FAIL] 1 20)", "([FAIL] 2 10)", "([FAIL] 2 20)"])
        self.assertEqual(self.interp.env.get_local("X"), "OLD")

    def test_close_accepts_argument_effects_without_visiting_other_choices(self):
        gen = self.interp.evaluate(parse(
            "[MIXED [FAIL] [ALT [SET X 1] [PCSET EXTRA T]] 10]"))
        next(gen)
        gen.close()
        self.assertEqual(self.interp.env.get_local("X"), 1)
        self.assertFalse(self.interp.env.has_constant("EXTRA"))

    def test_control_requests_in_arguments_do_not_execute_following_arguments(self):
        for source in (
            "[PROG () [+ [RETURN [AMONG (1 2)]] [UNKNOWN]] 99]",
            "[PROG () [MIXED [FAIL] [RETURN [AMONG (1 2)]] [UNKNOWN]] 99]",
        ):
            with self.subTest(source=source):
                self.assertEqual(self.values(source), [1, 2])
                self.assertEqual(self.interp.env._frames, [self.frame])

    def test_go_in_eager_arguments_preserves_outer_continuation(self):
        for call in ("[+ [DO [GO OUT]] [UNKNOWN]]",
                     "[MIXED [FAIL] [DO [GO OUT]] [UNKNOWN]]"):
            with self.subTest(call=call):
                source = f"[PROG () {call} OUT [RETURN [AMONG (7 8)]]]"
                self.assertEqual(self.values(source), [7, 8])
                self.assertEqual(self.interp.env._frames, [self.frame])

    def test_failure_in_one_prepared_call_allows_next_argument_combination(self):
        self.interp.register(RejectOne(self.interp))
        self.assertEqual(self.values("[REJECTONE [AMONG (1 2 3)]]"), [2, 3])
        self.assertEqual(self.interp._last_failure, "REJECTED")

    def test_named_failure_in_arguments_reaches_owning_fp(self):
        self.assertEqual(self.values("[FP POINT [+ [FAIL STOP POINT] 1] 9]"), [9])

    def test_call_error_rolls_back_effects_after_a_yield(self):
        self.interp.register(ExplodingAssignment(self.interp))
        gen = self.interp.evaluate(parse("[EXPLODING NEW]"))
        self.assertEqual(next(gen), "NEW")
        with self.assertRaisesRegex(PlannerRuntimeError, "error after success"):
            next(gen)
        self.assertEqual(self.interp.env.get_local("X"), "OLD")
        self.assertEqual(self.interp._trail.mark(), 0)
        self.assertIsNone(gen.gi_frame)

    def test_type_validation_follows_evaluation_of_all_arguments(self):
        with self.assertRaisesRegex(PlannerRuntimeError, r"\+: ожидалось число"):
            self.values("[+ INVALID [PCSET VISITED 1]]")
        self.assertEqual(self.interp.env.get_constant("VISITED"), 1)

    def test_eager_arity_error_still_evaluates_extra_arguments(self):
        with self.assertRaisesRegex(PlannerRuntimeError, "SET: ожидалось 2"):
            self.values("[SET X 1 [PCSET VISITED 2]]")
        self.assertEqual(self.interp.env.get_constant("VISITED"), 2)
        self.assertEqual(self.interp.env.get_local("X"), "OLD")

    def test_validation_uses_current_digits_and_function_name(self):
        self.interp.eval_form(parse("[DIGITS 2]"))
        with self.assertRaises(PlannerRuntimeError) as caught:
            self.values("[SET 1.23456 0]")
        self.assertIn("SET:", str(caught.exception))
        self.assertIn("1.23", str(caught.exception))
        self.assertNotIn("1.23456", str(caught.exception))

    def test_validation_error_closes_arguments_without_visiting_extra_choices(self):
        events = []

        class Observe(InterpreterFunction):
            name = "OBSERVE"
            signature = ArgumentSchema.fsubr(rest="forms")
            effects = EffectPolicy.CUSTOM

            def execute(self, args: tuple) -> EvalStream:
                try:
                    for value in (1, 2):
                        events.append(value)
                        yield value
                finally:
                    events.append("CLOSED")

        self.interp.register(Observe(self.interp))
        with self.assertRaises(PlannerRuntimeError):
            self.values("[+ [OBSERVE] INVALID]")
        self.assertEqual(events, [1, "CLOSED"])

    def test_if_only_validates_reached_clauses(self):
        self.assertEqual(self.values("[IF (T 7) INVALID]"), [7])
        with self.assertRaisesRegex(PlannerRuntimeError, "IF: клауза"):
            self.values("[IF ([FAIL] 7) INVALID]")

    def test_if_preserves_committed_condition_on_body_failure(self):
        self.assertEqual(self.values("[IF ([SET X 1] [FAIL]) (T .X)]"), [1])
        self.assertEqual(self.interp.env.get_local("X"), 1)

    def test_search_validates_options_before_running_patterns(self):
        self.interp.eval_form(parse("[DATA (P A)]"))
        with self.assertRaises(PlannerRuntimeError):
            self.values("[SEARCH (P [BE [PCSET VISITED T]]) (USE)]")
        self.assertFalse(self.interp.env.has_constant("VISITED"))

    def test_search_and_search1_restore_bindings_on_exhaustion(self):
        self.interp.eval_form(parse("[DATA (P A) (P B)]"))
        for name, expected in (("SEARCH", ["A", "B"]), ("SEARCH1", ["A"])):
            with self.subTest(name=name):
                gen = self.interp.evaluate(parse(f"[{name} (P *X)]"))
                seen = []
                for result in gen:
                    seen.append(self.interp.env.get_local("X"))
                    self.assertEqual(result.elements, ["P", seen[-1]])
                self.assertEqual(seen, expected)
                self.assertEqual(self.interp.env.get_local("X"), "OLD")

    def test_registered_alias_uses_the_function_schema_and_execution(self):
        class Sum(Add):
            name = "SUM"
            aliases = ("SUMALIAS",)

        self.interp.register(Sum(self.interp))
        self.assertEqual(self.values("[SUMALIAS [AMONG (1 2)] 10]"), [11, 12])
        with self.assertRaisesRegex(PlannerRuntimeError, "SUM:"):
            self.values("[SUMALIAS INVALID]")
