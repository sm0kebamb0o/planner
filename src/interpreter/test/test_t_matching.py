import unittest

from src.interpreter import PlannerInterpreter, PlannerRuntimeError
from src.interpreter.functions.matching.t_patterns import capture_t_pattern, match_t
from src.interpreter.values import BracketKind, NIL, PlannerList, ScaleValue
from src.lexer import Lexer
from src.parser import PlannerParser


def parse_form(source):
    return PlannerParser().parse(Lexer(source).tokenize()).forms[0]


class TestTMatching(unittest.TestCase):
    def setUp(self):
        self.interp = PlannerInterpreter()
        self.frame = self.interp.env.push_frame(["X", "Y", "Z"], {})

    def match(self, left, right):
        return match_t(
            capture_t_pattern(parse_form(left), self.interp.env),
            capture_t_pattern(parse_form(right), self.interp.env),
            self.interp._trail,
        )

    def evaluate(self, source):
        return self.interp.eval_form(parse_form(source))

    def test_capture_separates_equal_names_in_different_frames(self):
        caller = capture_t_pattern(parse_form("(P .X)"), self.interp.env)
        local = self.interp.env.push_frame(["X"], {})
        head = capture_t_pattern(parse_form("(P *X)"), self.interp.env)
        self.assertTrue(match_t(caller, head, self.interp._trail))
        self.assertTrue(self.match("(.X)", "(A)"))
        self.assertEqual(self.interp.env.get_local("X"), "A")
        self.interp.env.pop_frame()
        self.assertEqual(self.interp.env.get_local("X"), "A")
        self.interp.env._frames.append(local)
        self.evaluate("[SET X B]")
        self.assertEqual(self.interp.env.get_local("X"), "B")
        self.interp.env.pop_frame()
        self.assertEqual(self.interp.env.get_local("X"), "A")

    def test_transitive_links_and_reassignment_after_first_value(self):
        self.assertTrue(self.match("(*X)", "(*Y)"))
        self.assertTrue(self.match("(.Y)", "(.Z)"))
        self.assertTrue(self.match("(.Z)", "(A)"))
        self.assertEqual([self.interp.env.get_local(n) for n in ("X", "Y", "Z")],
                         ["A", "A", "A"])
        self.assertTrue(self.match("(*Y)", "(B)"))
        self.assertEqual([self.interp.env.get_local(n) for n in ("X", "Y", "Z")],
                         ["A", "B", "A"])

    def test_unresolved_links_survive_fresh_assignment_to_one_variable(self):
        self.assertTrue(self.match("(.X)", "(.Y)"))
        self.assertTrue(self.match("(*Y)", "(B)"))
        self.assertFalse(self.interp.env.has_value("X"))
        self.assertTrue(self.match("(.X)", "(A)"))
        self.assertEqual(self.interp.env.get_local("Y"), "B")

    def test_star_forgets_structural_constraint_without_changing_alias(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        self.assertTrue(self.match("(.Z)", "(.X)"))
        self.assertFalse(self.match("(.X)", "(Q)"))
        self.assertTrue(self.match("(*X)", "(Q)"))
        self.assertTrue(self.match("(.Y)", "(B)"))
        self.assertEqual(self.interp.env.get_local("X"), "Q")
        self.assertEqual(self.interp.env.get_local("Z"), PlannerList(["A", "B"]))

    def test_repeated_occurrences_are_matched_left_to_right(self):
        self.interp.env.set_local("X", "A")
        self.interp.env.set_local("Y", "B")
        self.assertTrue(self.match("(.X .Y)", "(*Y *X)"))
        self.assertEqual(self.interp.env.get_local("X"), "A")
        self.assertEqual(self.interp.env.get_local("Y"), "A")
        self.assertTrue(self.match("(*X *X)", "(A B)"))
        self.assertEqual(self.interp.env.get_local("X"), "B")
        self.assertTrue(self.match("(.Z)", "(.Z)"))
        self.assertFalse(self.interp.env.has_value("Z"))
        self.assertTrue(self.match("(*Z)", "(.Z)"))
        self.assertTrue(self.match("(*Z)", "(*Z)"))
        self.assertTrue(self.match("(.Z .Z)", "(A A)"))

    def test_late_mismatch_restores_values_links_and_trail(self):
        self.interp.env.set_local("X", "OLD")
        self.assertTrue(self.match("(.Y)", "(.Z)"))
        mark = self.interp._trail.mark()
        self.assertFalse(self.match("(*X .Y END)", "(NEW A NO)"))
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertEqual(self.interp.env.get_local("X"), "OLD")
        self.assertFalse(self.interp.env.has_value("Y"))
        self.assertFalse(self.interp.env.has_value("Z"))
        self.assertTrue(self.match("(.Z)", "(B)"))
        self.assertEqual(self.interp.env.get_local("Y"), "B")

    def test_constraint_intersection_determines_complete_value(self):
        self.assertTrue(self.match("(.X)", "((.Y B))"))
        self.assertTrue(self.match("(.X)", "((A .Z))"))
        self.assertEqual(self.interp.env.get_local("X"), PlannerList(["A", "B"]))
        self.assertEqual(self.interp.env.get_local("Y"), "A")
        self.assertEqual(self.interp.env.get_local("Z"), "B")

    def test_conflicting_intersection_restores_partial_refinements(self):
        self.assertTrue(self.match("(.X)", "((A .Y B))"))
        mark = self.interp._trail.mark()
        self.assertFalse(self.match("(.X)", "((A C D))"))
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertFalse(self.interp.env.has_value("Y"))
        self.assertTrue(self.match("(.X)", "((A E B))"))
        self.assertEqual(self.interp.env.get_local("Y"), "E")

    def test_occurs_check_rejects_direct_and_indirect_cycles(self):
        for left, right in (("(*X)", "((A (B *X)))"),
                            ("(.X)", "((A .X))"),
                            ("((A *X))", "(*X)")):
            with self.subTest(left=left, right=right):
                mark = self.interp._trail.mark()
                self.assertFalse(self.match(left, right))
                self.assertEqual(self.interp._trail.mark(), mark)
                self.assertEqual(self.frame.logical, {})
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        mark = self.interp._trail.mark()
        self.assertFalse(self.match("(.Y)", "((B .X))"))
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertFalse(self.interp.env.has_value("X"))
        self.assertTrue(self.match("(.Y)", "(C)"))
        self.assertEqual(self.interp.env.get_local("X"), PlannerList(["A", "C"]))

    def test_occurs_check_restores_preexisting_value_after_star(self):
        self.interp.env.set_local("X", "OLD")
        mark = self.interp._trail.mark()
        self.assertFalse(self.match("(*X)", "((A *X))"))
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertEqual(self.frame.bindings, {"X": "OLD"})
        self.assertEqual(self.frame.logical, {})

    def test_ground_dot_value_is_expression_before_nested_star(self):
        self.interp.env.set_local("X", PlannerList(["A"]))
        self.assertTrue(self.match("(.X)", "((*X))"))
        self.assertEqual(self.interp.env.get_local("X"), "A")

    def test_constants_numeric_values_and_list_kinds(self):
        self.interp.env.set_constant("C", PlannerList([1.0, ScaleValue(7, "7")]))
        self.assertTrue(self.match("(:C)", "((1 *7))"))
        self.assertTrue(self.match("(() .X)", "(() ())"))
        self.assertEqual(self.interp.env.get_local("X"), NIL)
        self.interp.env.set_constant("SQUARE", PlannerList(["A"], BracketKind.SQUARE))
        self.assertFalse(self.match("(:SQUARE)", "((A))"))
        self.assertTrue(self.match("(.Y)", "(:SQUARE)"))
        self.assertEqual(self.interp.env.get_local("Y"),
                         PlannerList(["A"], BracketKind.SQUARE))

    def test_missing_constant_rolls_back_earlier_bindings(self):
        self.interp.env.set_local("X", "OLD")
        mark = self.interp._trail.mark()
        self.assertFalse(self.match("(*X .Y)", "(NEW (A :MISSING))"))
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertEqual(self.frame.bindings, {"X": "OLD"})
        self.assertEqual(self.frame.logical, {})

    def test_capture_rejects_non_t_syntax_without_mutation(self):
        for source in ("X", ".X", "(A [])", "(A [FAIL])", "(A <>)",
                       "(A !*X)", "(A (!.X))"):
            with self.subTest(source=source):
                with self.assertRaises(PlannerRuntimeError):
                    capture_t_pattern(parse_form(source), self.interp.env)
                self.assertEqual(self.interp._trail.mark(), 0)
                self.assertEqual(self.frame.logical, {})
        with self.assertRaises(PlannerRuntimeError):
            capture_t_pattern(parse_form("(.UNDECLARED)"), self.interp.env)

    def test_ordinary_matching_checks_logical_constraint(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        self.assertTrue(self.match("(.Y)", "((B .Z))"))
        self.assertEqual(self.evaluate("[HASVAL X]"), NIL)
        with self.assertRaises(PlannerRuntimeError):
            self.evaluate(".X")
        mark = self.interp._trail.mark()
        self.assertEqual(self.evaluate("[IS .Y Q]"), NIL)
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertEqual(self.evaluate("[IS .Y (B C)]"), "T")
        self.assertEqual(self.evaluate("[HASVAL X]"), "T")
        self.assertEqual(self.interp.env.get_local("X"),
                         PlannerList(["A", PlannerList(["B", "C"])]))

    def test_set_detaches_state_and_undo_restores_constraint(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        mark = self.interp._trail.mark()
        self.evaluate("[SET Y NEW]")
        self.assertFalse(self.interp.env.has_value("X"))
        self.interp._trail.undo_to(mark)
        self.assertTrue(self.match("(.Y)", "(B)"))
        self.assertEqual(self.interp.env.get_local("X"), PlannerList(["A", "B"]))
        mark = self.interp._trail.mark()
        self.evaluate("[SET Y NEXT]")
        self.assertEqual(self.interp.env.get_local("X"), PlannerList(["A", "B"]))
        self.interp._trail.undo_to(mark)
        self.assertEqual(self.interp.env.get_local("Y"), "B")

    def test_segmented_matching_checks_logical_constraint(self):
        self.assertTrue(self.match("(.Y)", "((.Z 2))"))
        self.assertEqual(self.evaluate("[IS (A !.Y B) (A 1 2 B)]"), "T")
        self.assertEqual(self.interp.env.get_local("Z"), 1)
        self.interp._trail.undo_to(0)
        self.assertTrue(self.match("(.Y)", "((.Z))"))
        self.assertEqual(self.evaluate("[IS (A !.Y) (A)]"), NIL)
        self.assertFalse(self.interp.env.has_value("Z"))

    def test_permanent_assignment_does_not_commit_other_logical_changes(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        mark = self.interp._trail.mark()
        self.assertTrue(self.match("(.Y)", "(B)"))
        self.evaluate("[PSET Y PERMANENT]")
        self.interp._trail.undo_to(mark)
        self.assertEqual(self.interp.env.get_local("Y"), "PERMANENT")
        self.assertFalse(self.interp.env.has_value("X"))

    def test_unassign_detaches_logical_state(self):
        self.assertTrue(self.match("(.X)", "(.Y)"))
        self.evaluate("[UNASSIGN Y]")
        self.assertTrue(self.match("(.Y)", "(B)"))
        self.assertFalse(self.interp.env.has_value("X"))

    def test_undo_restores_original_frame_after_it_is_removed(self):
        self.assertTrue(self.match("(.X)", "(.Y)"))
        mark = self.interp._trail.mark()
        self.evaluate("[SET X NEW]")
        self.interp.env.pop_frame()
        other = self.interp.env.push_frame(["X"], {"X": "OTHER"})
        self.interp._trail.undo_to(mark)
        self.assertEqual(other.bindings, {"X": "OTHER"})
        self.interp.env.pop_frame()
        self.interp.env._frames.append(self.frame)
        self.assertTrue(self.match("(.Y)", "(A)"))
        self.assertEqual(self.interp.env.get_local("X"), "A")

    def test_search_resume_exhaustion_and_close_preserve_constraints(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        self.assertTrue(self.match("(.Y)", "((B .Z))"))
        self.evaluate("[DATA (P BAD) (P (B C)) (P (B D))]")
        mark = self.interp._trail.mark()
        gen = self.interp.evaluate(parse_form("[SEARCH (P .Y)]"))
        self.assertEqual(next(gen), PlannerList(["P", PlannerList(["B", "C"])]))
        self.assertEqual(self.interp.env.get_local("Z"), "C")
        self.assertEqual(next(gen), PlannerList(["P", PlannerList(["B", "D"])]))
        self.assertEqual(self.interp.env.get_local("Z"), "D")
        with self.assertRaises(StopIteration):
            next(gen)
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertFalse(self.interp.env.has_value("X"))
        self.assertFalse(self.interp.env.has_value("Z"))
        accepted = self.interp.evaluate(parse_form("[SEARCH (P .Y)]"))
        next(accepted)
        accepted.close()
        self.assertEqual(self.interp.env.get_local("X"),
                         PlannerList(["A", PlannerList(["B", "C"])]))

    def test_prog_return_preserves_all_search_alternatives(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        self.evaluate("[DATA (P B) (P C)]")
        gen = self.interp.evaluate(parse_form(
            "[PROG () [SEARCH (P .Y)] [RETURN .X]]"))
        self.assertEqual(list(gen), [PlannerList(["A", "B"]), PlannerList(["A", "C"])])
        self.assertFalse(self.interp.env.has_value("X"))
        self.assertEqual(self.interp.env.frame_depth(), 1)

    def test_nested_go_preserves_search_and_logical_state(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        self.evaluate("[DATA (P B) (P C)]")
        gen = self.interp.evaluate(parse_form(
            "[PROG () [DO [SEARCH (P .Y)] [GO DONE]] DONE .X]"))
        self.assertEqual(list(gen), [PlannerList(["A", "B"]), PlannerList(["A", "C"])])
        self.assertFalse(self.interp.env.has_value("X"))
        self.assertEqual(self.interp.env.frame_depth(), 1)

    def test_search_procedure_error_restores_logical_bindings(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        self.evaluate("[DB (P B) (COLOUR RED)]")
        mark = self.interp._trail.mark()
        with self.assertRaisesRegex(PlannerRuntimeError, "Неизвестная функция"):
            self.evaluate("[SEARCH (P .Y)"
                          " (TEST COLOUR [BE [DO [SET Y NEW] [UNKNOWN]]])]")
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertFalse(self.interp.env.has_value("X"))
        self.assertFalse(self.interp.env.has_value("Y"))
        self.assertTrue(self.match("(.Y)", "(C)"))
        self.assertEqual(self.interp.env.get_local("X"), PlannerList(["A", "C"]))

    def test_intersection_binding_and_reassignment(self):
        self.assertTrue(self.match("(.X)", "((A .Y))"))
        self.assertTrue(self.match("(.X)", "((A (B .Z)))"))
        self.assertFalse(self.interp.env.has_value("X"))
        self.assertFalse(self.interp.env.has_value("Y"))

        mark = self.interp._trail.mark()
        self.assertFalse(self.match("(.Y)", "(Q)"))
        self.assertEqual(self.interp._trail.mark(), mark)
        self.assertTrue(self.match("(.Y)", "((B C))"))
        original = PlannerList(["A", PlannerList(["B", "C"])])
        self.assertEqual(self.interp.env.get_local("X"), original)
        self.assertEqual(self.interp.env.get_local("Z"), "C")

        reassignment = self.interp._trail.mark()
        self.assertTrue(self.match("(*Y)", "(NEW)"))
        self.assertEqual(self.interp.env.get_local("Y"), "NEW")
        self.assertEqual(self.interp.env.get_local("X"), original)
        self.assertEqual(self.interp.env.get_local("Z"), "C")

        self.interp._trail.undo_to(reassignment)
        self.assertEqual(self.interp.env.get_local("Y"), PlannerList(["B", "C"]))
        self.interp._trail.undo_to(mark)
        self.assertFalse(self.interp.env.has_value("X"))
        self.assertFalse(self.interp.env.has_value("Y"))
        self.assertFalse(self.interp.env.has_value("Z"))


if __name__ == "__main__":
    unittest.main()
