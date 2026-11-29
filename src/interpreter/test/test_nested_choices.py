import unittest

from src.interpreter import PlannerInterpreter, PlannerRuntimeError
from src.interpreter.functions.codec import repr_value
from src.interpreter.values import PlannerList
from src.lexer import Lexer
from src.parser import PlannerParser


def parse(source):
    return PlannerParser().parse(Lexer(source).tokenize()).forms[0]


class TestNestedChoices(unittest.TestCase):
    def setUp(self):
        self.interp = PlannerInterpreter()
        self.frame = self.interp.env.push_frame(["X"], {"X": "OLD"})

    def stream(self, source):
        return self.interp.evaluate(parse(source))

    def values(self, source):
        return [repr_value(item) for item in self.stream(source)]

    def accept(self, source):
        return self.interp.eval_form(parse(source))

    def test_branches_resume_in_depth_first_order(self):
        for source, expected in (
            ("[AND [ALT () A] [ALT B C]]", ["()", "B", "C"]),
            ("[UNFALSE [ALT () A B]]", ["A", "B"]),
            ("[COND ([ALT () T] [ALT A B]) (T C)]", ["C", "A", "B"]),
            ("[IF (T [ALT A B]) ([UNKNOWN])]", ["A", "B"]),
            ("[IF ([ALT () T])]", ["()", "T"]),
            ("[PROG ((X 0)) [IF ([SET X [ALT 1 2]] [UNFALSE [EQ .X 2]] .X) (T 9)]]",
             ["2"]),
            ("[PROG ((X [ALT A B]) (Y [ALT 1 2])) (.X .Y)]",
             ["(A 1)", "(A 2)", "(B 1)", "(B 2)"]),
            ("[FIND [ALT 1 ALL] ((X [ALT 1 2])) [ALT .X [+ .X 10]]]",
             ["(1)", "(2)", "(11 1)", "(12 2)"]),
            ("[FP OUT [FP [ALT INNER OUT] [FAIL STOP OUT] 7] 9]", ["9"]),
            ("[FP [ALT A B] [ALT 1 2]]", ["1", "2", "1", "2"]),
            ("[LOOP I [ALT (1) (2)] [ALT .I [+ .I 10]]]", ["1", "11", "2", "12"]),
            ("[FOR I [ALT 0 2] [ALT .I [+ .I 10]]]", ["()", "2", "12", "2", "12"]),
            ("[PROG ((X 0)) [WHILE [AND [EQ .X 0] [ALT () T]] [SET X [ALT 1 2]]] .X]",
             ["0", "1", "2"]),
            ("[PROG ((X 0)) [UNTIL [SET X [+ .X [ALT 1 2]]] [GE .X 2]] .X]",
             ["2", "3", "2"]),
        ):
            with self.subTest(source=source):
                self.assertEqual(self.values(source), expected)
                self.assertEqual(self.interp.env._frames, [self.frame])

    def test_pattern_choices_including_nested_continuations(self):
        self.accept("[DEFINE K (KAPPA (A) [ET [NUM] [BE [SET X .A]]])]")
        self.accept("[DEFINE F (LAMBDA () [ALT 1 2])]")
        for pattern in ("[BE [ALT () T]]", "[PAT [ALT 1 2]]",
                        "[ONE-OF [ALT (1) (2)]]", "[GT [ALT 9 1]]", "[F]"):
            with self.subTest(pattern=pattern):
                self.assertEqual(self.values(f"[IS {pattern} 2]"), ["T"])
        for pattern, subject in (
            ("[K [ALT A B]]", "2"),
            ("[STAR [K [ALT A B]]]", "(2)"),
            ("([K [ALT A B]] .X)", "(2 B)"),
            ("[SAME (Y) [K [ALT A B]]]", "2"),
            ("[AUT [K [ALT A B]] [UNKNOWN]]", "2"),
            ("[WHEN ([K [ALT A B]] [NUM]) ([UNKNOWN])]", "2"),
        ):
            with self.subTest(pattern=pattern):
                source = f"[PROG () [UNFALSE [IS {pattern} {subject}]] [UNFALSE [EQ .X B]] .X]"
                self.assertEqual(self.values(source), ["B"])
                self.assertEqual(self.interp.env.get_local("X"), "OLD")
        self.assertEqual(self.values("[IS [NON [PAT [ALT 1 2]]] 2]"), ["()"])
        self.assertEqual(self.values("[IS [BE [FAIL STOP]] 2]"), [])

    def test_search_resumes_the_same_record_and_search1_accepts_one_binding(self):
        self.accept("[DB (P) (A 1 B 1)]")
        for name, expected in (("SEARCH", ["A", "B"]), ("SEARCH1", ["A"])):
            source = f"[{name} (P) (TEST [SET X [ALT A B]] 1)]"
            seen = []
            for item in self.stream(source):
                self.assertEqual(item, PlannerList(["P"]))
                seen.append(self.interp.env.get_local("X"))
            self.assertEqual(seen, expected)
            self.assertEqual(self.interp.env.get_local("X"), "OLD")
        gen = self.stream("[SEARCH (P) (TEST [SET X [ALT A B]] 1)]")
        next(gen)
        next(gen)
        gen.close()
        self.assertEqual(self.interp.env.get_local("X"), "B")

    def test_resumed_property_check_reads_current_entry(self):
        self.accept("[DB (P) (A 1 B 1)]")
        gen = self.stream("[SEARCH (P) (TEST [ALT A B] 1)]")
        self.assertEqual(next(gen), PlannerList(["P"]))
        self.accept("[PPUTA (P) B 2]")
        self.assertEqual(list(gen), [])
        self.assertEqual(self.values("[GETA (P) B]"), ["2"])

    def test_database_arguments_properties_and_fallbacks(self):
        gen = self.stream("[ASSERT (P [ALT A B]) (WITH C [ALT 1 2])]")
        seen = []
        for fact in gen:
            entry = self.interp.database.find(fact)
            seen.append((fact.elements[-1], entry.properties["C"]))
            self.assertEqual(len(list(self.interp.database.ids())), 1)
        self.assertEqual(seen, [("A", 1), ("A", 2), ("B", 1), ("B", 2)])
        self.assertEqual(len(list(self.interp.database.ids())), 0)

        self.assertEqual(self.values("[PASSERT (P [ALT A B])]"), ["(P A)", "(P B)"])
        self.assertEqual(self.values("[ASSERT (P A) (ELSE [ALT 1 2])]"), ["1", "2"])
        self.assertEqual(self.values("[ERASE (P [ALT A B])]"), ["(P A)", "(P B)"])
        self.assertEqual(self.values("[PERASE (P [ALT A B])]"), ["(P A)", "(P B)"])
        self.assertEqual(self.values("[DATA (P [ALT A B])]"), ["(P A)", "(P B)"])
        self.assertEqual(self.values("[DB (Q) (C [ALT 1 2])]"), ["(C 1)", "(C 2)"])
        self.assertEqual(self.values("[GETA (Q) C]"), ["1"])
        self.assertEqual(len(self.values("[CANDIDATES (P []) [ALT ASSERT ASSERT]]")), 2)

    def test_recommendations_names_and_bindings_resume_theorem_body(self):
        self.accept("[DEFINE A (CONSEQ () (P) [RETURN [ALT .X 7]]) (CLASS RULE)]")
        self.accept("[DEFINE B (CONSEQ () (P) [RETURN B])]")
        self.assertEqual(self.values("[APPLY (P) [ALT MISSING A B]]"), ["OLD", "7", "B"])
        self.assertEqual(self.values("[ACHIEVE (P) (FILTER [ALT (USE MISSING) (USE A) (USE B)])]"),
                         ["OLD", "7", "B"])
        source = "[ACHIEVE (P) (USE [ET [TEST [ALT OTHER CLASS] RULE] [BE [SET X [ALT 1 2]]]])]"
        self.assertEqual(self.values(source), ["1", "7", "2", "7"])
        self.assertEqual(self.interp.env.get_local("X"), "OLD")

    def test_try_can_reach_success_on_a_later_name_match(self):
        self.accept("[DEFINE A (CONSEQ () (P) [UNFALSE [EQ .X 2]] [RETURN OK])]")
        source = "[ACHIEVE (P) (TRY [BE [SET X [ALT 1 2]]])]"
        gen = self.stream(source)
        self.assertEqual(next(gen), "T")
        self.assertEqual(self.interp.env.get_local("X"), 2)
        self.assertEqual(list(gen), [])
        self.assertEqual(self.interp.env.get_local("X"), "OLD")

    def test_control_and_named_failure_from_nested_choices(self):
        for source, expected in (
            ("[PROG () [IS [AUT [BE [RETURN [ALT 1 2]]] []] 2] [UNKNOWN]]", ["1", "2"]),
            ("[PROG () [IS [BE [GO OUT]] 1] [UNKNOWN] OUT [RETURN 7]]", ["7"]),
            ("[PROG () [FIND ALL () [RETURN [ALT 1 2]]] [UNKNOWN]]", ["1", "2"]),
            ("[PROG () [FOR X [RETURN [ALT 1 2]] [UNKNOWN]] [UNKNOWN]]", ["1", "2"]),
            ("[FP OUT [AND T [FAIL STOP OUT]] 5]", ["5"]),
        ):
            with self.subTest(source=source):
                self.assertEqual(self.values(source), expected)
                self.assertEqual(self.interp.env._frames, [self.frame])

    def test_alt_keeps_prefix_bindings_between_results(self):
        gen = self.stream("[ALT [PROG () [SET X A] [AMONG (1 2)]] 3]")
        for value, binding in ((1, "A"), (2, "A"), (3, "OLD")):
            self.assertEqual(next(gen), value)
            self.assertEqual(self.interp.env.get_local("X"), binding)
        self.assertEqual(list(gen), [])

    def test_errors_release_frames_and_argument_bindings(self):
        for source in ("[IS [ONE-OF [SET X 0]] 1]", "[LOOP I [SET X 0] T]",
                       "[APPLY (P) [SET X 0]]", "[ACHIEVE (P) (FILTER [SET X INVALID])]"):
            with self.subTest(source=source), self.assertRaises(PlannerRuntimeError):
                self.values(source)
            self.assertEqual(self.interp.env.get_local("X"), "OLD")
            self.assertEqual(self.interp.env._frames, [self.frame])
            self.assertEqual(self.interp._trail.mark(), 0)
