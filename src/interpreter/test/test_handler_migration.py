import inspect
import unittest

from src.interpreter import PlannerInterpreter, PlannerRuntimeError
from src.interpreter.functions.arguments import ArgumentSchema
from src.interpreter.functions.base import InterpreterFunction, InterpreterMatcher
from src.interpreter.values import PlannerList
from src.lexer import Lexer
from src.parser import PlannerParser
from src.parser.ast.nodes import CallNode


def parse(source):
    return PlannerParser().parse(Lexer(source).tokenize()).forms[0]


class Pair(InterpreterFunction):
    name = "PAIR"
    signature = ArgumentSchema.subr("choice", "result")

    def execute(self, args):
        yield PlannerList(list(args))


class TestHandlerMigration(unittest.TestCase):
    def setUp(self):
        self.interp = PlannerInterpreter()
        self.outer = self.interp.env.push_frame(["X"], {"X": "OUTER"})

    def values(self, source):
        return list(self.interp.evaluate(parse(source)))

    def define(self, source):
        self.interp.eval_form(parse(source))

    def test_all_language_handlers_use_the_generator_contract(self):
        for registry, base, method in (
            (self.interp._builtins, InterpreterFunction, "execute"),
            (self.interp._matchers, InterpreterMatcher, "match"),
        ):
            for name, handler in registry.items():
                with self.subTest(name=name, method=method):
                    self.assertIsInstance(handler, base)
                    self.assertIs(handler.interpreter, self.interp)
                    self.assertIn(name, (handler.name, *handler.aliases))
                    self.assertIsInstance(handler.signature, ArgumentSchema)
                    self.assertTrue(inspect.isgeneratorfunction(getattr(handler, method)))

    def test_failed_later_argument_resumes_previous_argument(self):
        self.interp.register(Pair(self.interp))
        values = self.values("[PAIR [SET X [ALT 1 2]] [UNFALSE [EQ .X 2]]]")
        self.assertEqual(values, [PlannerList([2, "T"])])
        self.assertEqual(self.interp.env.get_local("X"), "OUTER")

    def test_user_function_and_matcher_share_name_and_can_be_redefined(self):
        self.define("[DEFINE F (LAMBDA (X) [AMONG (.X 7)])]")
        self.define("[DEFINE F (KAPPA (X) .X)]")
        self.assertIsInstance(self.interp._functions["F"], InterpreterFunction)
        self.assertIsInstance(self.interp._matchers["F"], InterpreterMatcher)
        self.assertEqual(self.values("[F [ALT 1 2]]"), [1, 7, 2, 7])
        self.assertEqual(self.values("[IS [F [ALT 1 2]] 2]"), ["T"])
        self.define("[DEFINE F (KAPPA (X) [GT .X])]")
        self.assertEqual(self.values("[IS [F 1] 2]"), ["T"])
        self.define("[DEFINE F (LAMBDA (X) .X)]")
        self.assertEqual(self.values("[F 3]"), [3])
        self.assertEqual(self.interp.env._frames, [self.outer])

    def test_raw_lambda_and_kappa_parameters_preserve_their_representation(self):
        self.define("[DEFINE SOURCE (LAMBDA *ARGS .ARGS)]")
        form = parse("[SOURCE [FAIL]]")
        value = self.interp.eval_form(form)
        self.assertIsInstance(value.elements[0], CallNode)
        self.assertIs(value.elements[0], form.args[0])
        self.define("[DEFINE QUOTED (KAPPA (*P) .P)]")
        self.assertEqual(self.values("[IS [QUOTED [FAIL]] [QUOTE [FAIL]]]"), ["T"])

    def test_matcher_releases_argument_choices_after_later_failure(self):
        self.define("[DEFINE K (KAPPA (A B) [])]")
        self.assertEqual(self.values("[IS [K [SET X [ALT 1 2]] [FAIL STOP]] 0]"), [])
        self.assertEqual(self.interp.env.get_local("X"), "OUTER")
        self.assertEqual(self.interp._last_failure, "STOP")

    def test_theorem_recommendation_can_call_kappa_and_resume_rule_body(self):
        self.define("[DEFINE RULE (CONSEQ () (P) [RETURN [ALT 10 20]]) (CLASS RULE)]")
        self.define("[DEFINE SELECTED (KAPPA () [TEST CLASS RULE])]")
        stream = self.interp.evaluate(parse("[ACHIEVE (P) (USE [SELECTED])]"))
        self.assertEqual(next(stream), 10)
        self.assertEqual(self.interp.env._frames, [self.outer])
        self.assertEqual(list(stream), [20])
        self.assertEqual(self.interp.env._frames, [self.outer])

    def test_named_call_keeps_a_long_short_circuit_body_lazy(self):
        truth = parse("T")
        unreachable = parse("[UNKNOWN]")
        stream = self.interp.call("OR", [truth, *([unreachable] * 1500)])
        self.assertEqual(list(stream), ["T"])

    def test_computed_head_still_requires_a_function_name(self):
        with self.assertRaises(PlannerRuntimeError):
            self.values("[PROG () [[RETURN 1] [UNKNOWN]]]")
        self.assertEqual(self.interp.env._frames, [self.outer])
