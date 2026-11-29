import unittest

from src.interpreter import PlannerInterpreter
from src.interpreter.values import NIL
from src.lexer import Lexer
from src.parser import PlannerParser


class TestOr(unittest.TestCase):
    def setUp(self):
        self.interp = PlannerInterpreter()

    def stream(self, source):
        form = PlannerParser().parse(Lexer(source).tokenize()).forms[0]
        return self.interp.evaluate(form)

    def test_outer_prog_can_reject_first_truthy_choice(self):
        source = "[PROG (X) [SET X [OR [AMONG (1 2)] [UNKNOWN]]] [UNFALSE [EQ .X 2]] .X]"
        self.assertEqual(list(self.stream(source)), [2])

    def test_false_branches_and_failure(self):
        for source, expected in (
            ("[OR [ALT () 7] [ALT 9 10]]", [9, 10, 7]),
            ("[OR [ALT () 7] [FAIL]]", [7]),
            ("[OR [FAIL] [UNKNOWN]]", []),
            ("[OR () ()]", [NIL]),
            ("[OR]", [NIL]),
        ):
            with self.subTest(source=source):
                self.assertEqual(list(self.stream(source)), expected)

    def test_bindings_follow_active_choices_and_close_accepts_them(self):
        env = self.interp.env
        env.push_frame(["X", "Y"], {"X": "OLD", "Y": "OLD"})
        source = "[OR [SET X [ALT () 7]] [SET Y [ALT 9 10]]]"
        stream = self.stream(source)
        for value, x, y in ((9, NIL, 9), (10, NIL, 10), (7, 7, "OLD")):
            self.assertEqual(next(stream), value)
            self.assertEqual((env.get_local("X"), env.get_local("Y")), (x, y))
        self.assertEqual(list(stream), [])
        self.assertEqual((env.get_local("X"), env.get_local("Y")), ("OLD", "OLD"))
        self.assertEqual(self.interp._trail.mark(), 0)

        stream = self.stream(source)
        self.assertEqual(next(stream), 9)
        stream.close()
        self.assertEqual((env.get_local("X"), env.get_local("Y")), (NIL, 9))

    def test_control_requests_remain_resumable(self):
        for source, expected in (
            ("[PROG () [OR () [RETURN [AMONG (1 2)]] [UNKNOWN]] 99]", [1, 2]),
            ("[PROG () [OR [DO [GO OUT]] [UNKNOWN]] OUT [RETURN [ALT 3 4]]]", [3, 4]),
            ("[FP OUT [OR () [FAIL STOP OUT] [UNKNOWN]] 5]", [5]),
        ):
            with self.subTest(source=source):
                self.assertEqual(list(self.stream(source)), expected)
                self.assertEqual(self.interp.env._frames, [])
