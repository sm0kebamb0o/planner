import unittest

from src.interpreter import PlannerInterpreter, PlannerRuntimeError
from src.interpreter.functions import codec
from src.interpreter.signals import PlannerFailure
from src.interpreter.values import NIL, PlannerList
from src.lexer import Lexer
from src.parser import PlannerParser


def parse(source):
    return PlannerParser().parse(Lexer(source).tokenize())


class TestTheorems(unittest.TestCase):
    def setUp(self):
        self.interp = PlannerInterpreter()

    def value(self, source):
        result = NIL
        for form in parse(source).forms:
            result = self.interp.eval_form(form)
        return result

    def text(self, source):
        return codec.repr_value(self.value(source))

    def test_goal_keeps_or_releases_head_bindings_after_second_result(self):
        self.value("[DB (P 1) (CLASS FACT)]"
                   "[DEFINE RULE (CONSEQ (Y) (P *Y) [IS .Y 2] [RETURN .Y]) (CLASS RULE)]")
        frame = self.interp.env.push_frame(["X"], {"X": "OLD"})
        goal = parse("[GOAL (P *X) (TEST CLASS FACT) (USE [TEST CLASS RULE])]").forms[0]
        for accept in (False, True):
            with self.subTest(accept=accept):
                gen = self.interp.evaluate(goal)
                try:
                    self.assertEqual(next(gen), PlannerList(["P", 1]))
                    self.assertEqual(self.interp.env.get_local("X"), 1)
                    self.assertEqual(next(gen), 2)
                    self.assertEqual(self.interp.env.get_local("X"), 2)
                    if accept:
                        gen.close()
                    else:
                        with self.assertRaises(StopIteration):
                            next(gen)
                    self.assertEqual(self.interp.env.get_local("X"), 2 if accept else "OLD")
                    self.assertEqual(self.interp.env._frames, [frame])
                finally:
                    gen.close()

    def test_test_matcher_can_transfer_control_while_choosing_theorem(self):
        self.value("[DEFINE RULE (CONSEQ () (P) [UNKNOWN]) (CLASS RULE)]")
        node = parse("[PROG () [ACHIEVE (P) (USE [TEST CLASS [BE [RETURN [AMONG (7 8)]]]])]"
                     " [UNKNOWN]]").forms[0]
        self.assertEqual(list(self.interp.evaluate(node)), [7, 8])
        self.assertEqual(self.interp.env._frames, [])

    def test_function_named_test_coexists_with_theorem_property_matcher(self):
        self.value("[DEFINE TEST (LAMBDA () FUNCTION)]"
                   "[DEFINE RULE (CONSEQ () (P) [RETURN PROOF]) (CLASS RULE)]")
        self.assertEqual(self.text("([TEST] [IS [TEST CLASS RULE] RULE])"), "(FUNCTION T)")
        self.assertEqual(self.value("[IS [TEST [UNKNOWN] RULE] MISSING]"), NIL)

    def test_property_matcher_checks_pair_structure_before_subject_or_effects(self):
        for pattern in ("[TEST]", "[TEST CLASS]", "[TEST [PCSET TOUCHED 1] RULE EXTRA]"):
            with self.subTest(pattern=pattern), self.assertRaisesRegex(
                PlannerRuntimeError, "TEST: требуются пары"
            ):
                self.value(f"[IS {pattern} MISSING]")
        self.assertFalse(self.interp.env.has_constant("TOUCHED"))

    def test_proof_and_external_binding(self):
        self.value("[DATA (PARROT KESHA) (PARROT ZHEKA)]"
                   "[DEFINE BIRD-RULE (CONSEQ (X) (BIRD *X)"
                   " [SEARCH (PARROT .X)] .X)]")
        self.assertEqual(self.text("[ACHIEVE (BIRD KESHA)]"), "KESHA")
        self.assertEqual(self.text("[FIND ALL (X) .X [ACHIEVE (BIRD *X)]]"),
                         "(ZHEKA KESHA)")
        self.assertEqual(self.interp.env.frame_depth(), 0)
        with self.assertRaises(PlannerFailure):
            self.value("[SEARCH (BIRD KESHA)]")

    def test_use_preserves_internal_and_next_theorem_choices(self):
        self.value("[DEFINE FIRST (CONSEQ () (P) [AMONG (A B)])]"
                   "[DEFINE SECOND (CONSEQ () (P) [RETURN C])]")
        self.assertEqual(self.text("[FIND ALL (X) .X"
                                   " [SET X [ACHIEVE (P)]]]"), "(C B A)")

    def test_failed_attempt_rolls_back_before_next_theorem(self):
        self.value("[DEFINE BAD (CONSEQ () (P) [ASSERT (LEAK)] [FAIL BAD])]"
                   "[DEFINE GOOD (CONSEQ () (P) [RETURN OK])]")
        self.assertEqual(self.text("[ACHIEVE (P)]"), "OK")
        with self.assertRaises(PlannerFailure):
            self.value("[SEARCH (LEAK)]")

    def test_recursive_goal_transitivity(self):
        self.value("[DATA (LESS A B) (LESS B C) (LESS C D)]"
                   "[DEFINE TRANS (CONSEQ (X Y Z) (LESS *X *Z)"
                   " [SEARCH (LESS .X *Y)] [GOAL (LESS .Y .Z)])]")
        self.assertEqual(self.text("[GOAL (LESS A D)]"), "(LESS C D)")
        self.assertEqual(self.text("[FIND ALL (Z) .Z [GOAL (LESS A *Z)]]"), "(D C B)")
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_definition_validates_without_executing_or_replacing_existing_rule(self):
        self.value("[DEFINE RULE (CONSEQ () (P) [RETURN OLD]) (CODE [FAIL])]")
        self.assertEqual(self.text("[GETH RULE CODE]"), "[FAIL]")
        for source in (
                "[DEFINE RULE (CONSEQ () (P))]",
                "[DEFINE RULE (CONSEQ () (P []) [RETURN NEW])]",
                "[DEFINE RULE (CONSEQ () (P !*X) [RETURN NEW])]",
                "[DEFINE RULE (CONSEQ (1) (P) [RETURN NEW])]",
                "[DEFINE RULE (CONSEQ () (P) [RETURN NEW]) (CLASS)]",
                "[DEFINE RULE (CONSEQ () (P) [RETURN NEW]) ()]",
                "[DEFINE F (LAMBDA () 1) (CLASS 1)]"):
            with self.subTest(source=source), self.assertRaises(PlannerRuntimeError):
                self.value(source)
        self.assertEqual(self.text("[ACHIEVE (P)]"), "OLD")

    def test_initializers_labels_and_local_variables(self):
        self.value("[DEFINE RULE (CONSEQ ((X A) (Y .X)) (P .Y)"
                   " [GO DONE] [FAIL] DONE [RETURN .X])]")
        self.assertEqual(self.text("[PROG ((X OUTER)) ([ACHIEVE (P A)] .X)]"),
                         "(A OUTER)")
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_nil_is_a_successful_proof(self):
        self.value("[DEFINE RULE (CONSEQ () (P) [RETURN ()])]")
        self.assertEqual(self.value("[ACHIEVE (P)]"), NIL)
        self.assertEqual(self.text("[FIND ALL (X) .X [SET X [ACHIEVE (P)]]]"), "(())")

    def test_apply_keeps_body_choices_without_choosing_other_rules(self):
        self.value("[DEFINE FIRST (CONSEQ () (P) [AMONG (A B)])]"
                   "[DEFINE SECOND (CONSEQ () (P) [RETURN C])]")
        self.assertEqual(self.text("[FIND ALL (X) .X [SET X [APPLY (P) FIRST]]]"), "(B A)")
        self.assertEqual(self.text("[APPLY (P) [QUOTE SECOND]]"), "C")
        for source in ("[APPLY (P) MISSING]", "[APPLY (Q) FIRST]"):
            with self.subTest(source=source), self.assertRaises(PlannerFailure) as caught:
                self.value(source)
            self.assertEqual(caught.exception.message, "APPLY")

    def test_theorem_types_are_selected_separately(self):
        self.value("[DEFINE C (CONSEQ () (P) [RETURN CONSEQUENCE])]"
                   "[DEFINE A (ANTEC () (P) [RETURN ANTECEDENT])]"
                   "[DEFINE E (ERASING () (P) [RETURN ERASURE])]")
        self.assertEqual(self.text("[ACHIEVE (P)]"), "CONSEQUENCE")
        self.assertEqual(self.text("[DRAW (P)]"), "ANTECEDENT")
        self.assertEqual(self.text("[CHANGE (P)]"), "ERASURE")
        self.assertEqual(self.text("[APPLY (P) E]"), "ERASURE")

    def test_explicit_repeated_names_and_pattern_recommendations(self):
        self.value("[DEFINE A (CONSEQ () (P) [RETURN A])]"
                   "[DEFINE B (CONSEQ () (P) [RETURN B])]")
        self.assertEqual(self.text("[FIND ALL (X) .X"
                                   " [SET X [ACHIEVE (P) (USE A A [])]]]"), "(B A A)")
        self.assertEqual(self.text("[ACHIEVE (P) (USE [NON A])]"), "B")
        self.assertEqual(self.text("[FIND ALL (X) .X"
                                   " [SET X [ACHIEVE (P) (USE [] [])]]]"), "(B A)")

    def test_name_matching_binds_caller_variable_and_undoes_rejected_choice(self):
        self.value("[DEFINE A (CONSEQ () (P) [FAIL])]"
                   "[DEFINE B (CONSEQ () (P) [RETURN OK])]")
        self.assertEqual(self.text("[PROG (NAME) [ACHIEVE (P) (USE *NAME)] .NAME]"), "B")
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_filter_is_evaluated_once_and_empty_filter_succeeds(self):
        self.value("[PCSET COUNT 0]"
                   "[DEFINE A (CONSEQ () (P) [AMONG (A B)])]")
        self.assertEqual(self.text(
            "[FIND ALL (X) .X [SET X [ACHIEVE (P)"
            " (FILTER [DO [PCSET COUNT [+ :COUNT 1]] [QUOTE (USE A)]])]]]"), "(B A)")
        self.assertEqual(self.value(":COUNT"), 1)
        self.assertEqual(self.value("[ACHIEVE (P) (FILTER ())]"), NIL)
        with self.assertRaises(PlannerRuntimeError):
            self.value("[ACHIEVE (P) (FILTER (FILTER (USE)))]")

    def test_use1_cuts_body_and_next_theorem_but_keeps_outer_undo(self):
        self.value("[DEFINE A (CONSEQ () (P) [ASSERT (EFFECT)] [AMONG (A B)])]"
                   "[DEFINE B (CONSEQ () (P) [PASSERT (UNEXPECTED)] [RETURN C])]")
        gen = self.interp.evaluate(parse("[ACHIEVE (P) (USE1)]").forms[0])
        self.assertEqual(next(gen), "A")
        self.assertIsNotNone(self.interp.database.find(PlannerList(["EFFECT"])))
        with self.assertRaises(StopIteration):
            next(gen)
        self.assertIsNone(self.interp.database.find(PlannerList(["EFFECT"])))
        self.assertIsNone(self.interp.database.find(PlannerList(["UNEXPECTED"])))
        self.assertEqual(self.value("[ACHIEVE (P) (USE1)]"), "A")
        self.assertIsNotNone(self.interp.database.find(PlannerList(["EFFECT"])))
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_try_accumulates_successful_effects_and_cuts_each_body(self):
        self.value("[DEFINE A (CONSEQ () (P) [ASSERT (A)] [AMONG (1 2)])]"
                   "[DEFINE B (CONSEQ () (P) [SEARCH (A)] [ASSERT (B)] [RETURN ()])]")
        gen = self.interp.evaluate(parse("[ACHIEVE (P) (TRY)]").forms[0])
        self.assertEqual(next(gen), "T")
        self.assertIsNotNone(self.interp.database.find(PlannerList(["A"])))
        self.assertIsNotNone(self.interp.database.find(PlannerList(["B"])))
        with self.assertRaises(StopIteration):
            next(gen)
        self.assertEqual(tuple(self.interp.database.ids()), ())

    def test_try_skips_mismatching_head_but_propagates_body_failure(self):
        self.value("[DEFINE WRONG (CONSEQ () (Q) [FAIL WRONG])]"
                   "[DEFINE A (CONSEQ () (P) [ASSERT (TEMP)] [RETURN OK])]"
                   "[DEFINE BAD (CONSEQ () (P) [FAIL STOP])]"
                   "[DEFINE LAST (CONSEQ () (P) [PASSERT (LATE)] [RETURN OK])]")
        self.assertEqual(self.value("[ACHIEVE (P) (TRY WRONG A)]"), "T")
        self.value("[ERASE (TEMP)]")
        with self.assertRaises(PlannerFailure) as caught:
            self.value("[ACHIEVE (P) (TRY WRONG A BAD LAST)]")
        self.assertEqual(caught.exception.message, "STOP")
        self.assertEqual(tuple(self.interp.database.ids()), ())
        self.assertEqual(self.value("[ACHIEVE (ABSENT) (TRY)]"), "T")

    def test_context_operations_and_apply_context(self):
        self.value("[DEFINE A (CONSEQ () (P) [RETURN ([GETREC] [GETPOSS])])]"
                   "[DEFINE B (CONSEQ () (P) [RETURN B])]")
        self.assertEqual(self.text("[ACHIEVE (P) (USE A [])]"),
                         "((USE A []) (B))")
        self.assertEqual(self.text("[APPLY (P) A]"), "(A ())")
        for name in ("GETREC", "GETPOSS", "PUTREC", "UNIQUE"):
            args = " (USE)" if name == "PUTREC" else ""
            with self.subTest(name=name), self.assertRaises(PlannerFailure) as caught:
                self.value(f"[{name}{args}]")
            self.assertEqual(caught.exception.message, name)

    def test_pending_recommendation_survives_failed_attempt(self):
        self.value("[DEFINE A (CONSEQ () (P) [PUTREC (USE C)] [FAIL])]"
                   "[DEFINE B (CONSEQ () (P) [RETURN B])]"
                   "[DEFINE C (CONSEQ () (P) [RETURN C])]")
        self.assertEqual(self.value("[ACHIEVE (P) (USE A B)]"), "C")

    def test_context_is_hidden_from_sibling_arguments(self):
        self.value("[DEFINE A (CONSEQ () (P) [AMONG (A B)])]")
        self.assertEqual(self.text("([ACHIEVE (P)] [GATE [GETREC]])"), "(A ())")
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_goal_facts_precede_theorems_and_test_only_checks_facts(self):
        self.value("[DB (P A) (CLASS 1) (P B) (CLASS 2)]"
                   "[DEFINE RULE (CONSEQ () (P C) [RETURN PROOF]) (CLASS 9)]")
        self.assertEqual(self.text("[FIND ALL (X) .X [GOAL (P *X) (TEST CLASS 2)]]"),
                         "(C B)")
        self.assertEqual(self.value("[GOAL (P C) (TEST CLASS 2)]"), "PROOF")

    def test_goal_use1_searches_one_fact_then_one_theorem(self):
        self.value("[DATA (P A) (P B)]"
                   "[DEFINE RULE (CONSEQ () (P C) [RETURN PROOF])]")
        self.assertEqual(self.text("[FIND ALL (X) .X [GOAL (P *X) (USE1)]]"), "(C A)")

    def test_stored_goal_patterns(self):
        self.value("[DEFINE RULE (CONSEQ (X) (P *X) [IS .X A] [RETURN .X])]")
        self.assertEqual(self.text("[PROG (P X) [SET P [QUOTE (P *X)]]"
                                   " [ACHIEVE .P] .X]"), "A")

    def test_unique_stops_recursive_repeated_goal(self):
        self.value("[DEFINE LOOP (CONSEQ (X) (P *X) [UNIQUE] [GOAL (P .X)])]")
        with self.assertRaises(PlannerFailure):
            self.value("[ACHIEVE (P A)]")
        self.assertEqual(self.interp.env.frame_depth(), 0)
        self.value("[DEFINE BASE (CONSEQ () (P A) [RETURN FOUND])]")
        self.assertEqual(self.value("[ACHIEVE (P A)]"), "FOUND")

    def test_unique_distinguishes_theorem_types(self):
        self.value("[DEFINE A (CONSEQ () (P) [DRAW (P)])]"
                   "[DEFINE B (ANTEC () (P) [UNIQUE] [RETURN OK])]")
        self.assertEqual(self.value("[ACHIEVE (P)]"), "OK")

    def test_property_recommendations_and_reversible_properties(self):
        self.value("[DEFINE A (CONSEQ () (P) [RETURN A]) (CLASS 1)]"
                   "[DEFINE B (CONSEQ () (P) [RETURN B]) (CLASS 2)]")
        self.assertEqual(self.value("[ACHIEVE (P) (USE [TEST CLASS 2])]"), "B")
        self.assertEqual(self.text("[PROG (C) [ACHIEVE (P) (USE [TEST CLASS *C])] .C]"), "1")
        self.value("[GATE [PUTH A CLASS 3] [FAIL]]")
        self.assertEqual(self.value("[GETH A CLASS]"), 1)
        self.value("[GATE [PPUTH A CLASS 4] [FAIL]]")
        self.assertEqual(self.value("[GETH A CLASS]"), 4)
        self.assertEqual(self.value("[GETH A MISSING]"), NIL)

    def test_nested_go_hides_context_and_does_not_create_fallback_success(self):
        self.value("[DEFINE JUMP (CONSEQ () (P) [DO [GO OUT]])]"
                   "[DEFINE FALLBACK (CONSEQ () (P) [RETURN BAD])]")
        gen = self.interp.evaluate(parse(
            "[PROG () [ACHIEVE (P)] OUT [GATE [GETREC]]]").forms[0])
        self.assertEqual(list(gen), [NIL])
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_nested_do_return_ends_do_and_theorem_return_has_alternatives(self):
        self.value("[DEFINE RULE (CONSEQ (X) (P)"
                   " [SET X [DO [RETURN A]]] [RETURN [AMONG (.X B)]])]")
        self.assertEqual(self.text("[FIND ALL (X) .X [SET X [ACHIEVE (P)]]]"), "(B A)")

    def test_named_failure_escapes_theorem_selection(self):
        self.value("[DEFINE RULE (CONSEQ () (P) [FAIL STOP OUT])]"
                   "[DEFINE FALLBACK (CONSEQ () (P) [RETURN BAD])]")
        self.assertEqual(self.value("[FP OUT [ACHIEVE (P)] [QUOTE OK]]"), "OK")

    def test_runtime_error_cleans_frames_and_reversible_effects(self):
        self.value("[DEFINE RULE (CONSEQ () (P) [ASSERT (TEMP)] [UNKNOWN])]")
        with self.assertRaises(PlannerRuntimeError):
            self.value("[ACHIEVE (P)]")
        self.assertEqual(self.interp.env.frame_depth(), 0)
        self.assertEqual(tuple(self.interp.database.ids()), ())
        self.assertEqual(self.interp._trail.mark(), 0)

    def test_structural_constraints_flow_from_head_to_caller(self):
        self.value("[DATA (VALUE B) (VALUE C)]"
                   "[DEFINE WRAP (CONSEQ (X) (WRAPPED (A *X))"
                   " [SEARCH (VALUE .X)] [RETURN .X])]")
        self.assertEqual(self.text("[FIND ALL (X) .X [ACHIEVE (WRAPPED *X)]]"),
                         "((A C) (A B))")

    def test_failed_head_restores_bindings_before_next_explicit_rule(self):
        self.value("[DEFINE BAD (CONSEQ (X) (P *X NO) [RETURN BAD])]"
                   "[DEFINE GOOD (CONSEQ (X) (P *X YES) [RETURN .X])]")
        self.assertEqual(self.text("[PROG ((X OLD))"
                                   " [ACHIEVE (P .X YES) (USE BAD GOOD)] .X]"), "OLD")
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_initialization_failure_propagates_in_try(self):
        self.value("[DEFINE A (CONSEQ ((X [FAIL INIT])) (P) [RETURN BAD])]"
                   "[DEFINE B (CONSEQ () (P) [RETURN OK])]")
        self.assertEqual(self.value("[ACHIEVE (P)]"), "OK")
        with self.assertRaises(PlannerFailure) as caught:
            self.value("[ACHIEVE (P) (TRY)]")
        self.assertEqual(caught.exception.message, "INIT")
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_initializer_enumerates_values_and_own_control_requests(self):
        self.value("[DEFINE FIRST (CONSEQ ((X [AMONG (A B)])) (P) [RETURN .X])]"
                   "[DEFINE JUMP (CONSEQ ((X [GO DONE])) (Q) [FAIL] DONE [RETURN JUMP])]"
                   "[DEFINE EARLY (CONSEQ ((X [RETURN [AMONG (A B)]])) (R) [FAIL])]")
        self.assertEqual(self.text("[FIND ALL (X) .X [SET X [ACHIEVE (P)]]]"), "(B A)")
        self.assertEqual(self.value("[ACHIEVE (Q)]"), "JUMP")
        self.assertEqual(self.text("[FIND ALL (X) .X [SET X [ACHIEVE (R)]]]"), "(B A)")
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_invalid_recommendations_are_rejected_before_filter_effects(self):
        for source in (
                "[ACHIEVE (P []) (FILTER [PCSET TOUCHED T])]",
                "[ACHIEVE (P) (USE !*X)]",
                "[ACHIEVE (P) (FILTER [PCSET TOUCHED T] ())]",
                "[GOAL (P) (FILTER [PCSET TOUCHED T]) (TEST CLASS)]",
                "[GOAL (P) (USE) (TRY)]"):
            with self.subTest(source=source), self.assertRaises(PlannerRuntimeError):
                self.value(source)
            self.assertFalse(self.interp.env.has_constant("TOUCHED"))
            self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_limited_find_closes_theorem_continuations(self):
        self.value("[PCSET COUNT 0]"
                   "[DEFINE RULE (CONSEQ () (P) [AMONG (A B)]"
                   " [PCSET COUNT [+ :COUNT 1]])]")
        self.assertEqual(self.text("[FIND 1 (X) .X [SET X [ACHIEVE (P)]]]"), "(1)")
        self.assertEqual(self.value(":COUNT"), 1)
        self.assertEqual(self.interp.env.frame_depth(), 0)

    def test_goal_test_control_exhaustion_does_not_call_theorems(self):
        self.value("[DB (P A) (CLASS 1)]"
                   "[DEFINE BAD (CONSEQ () (P A) [PASSERT (UNEXPECTED)] [RETURN BAD])]")
        gen = self.interp.evaluate(parse(
            "[PROG () [GOAL (P A) (TEST CLASS [BE [GO OUT]])]"
            " OUT [RETURN AFTER]]").forms[0])
        self.assertEqual(list(gen), ["AFTER"])
        self.assertIsNone(self.interp.database.find(PlannerList(["UNEXPECTED"])))
        self.assertEqual(self.interp.env.frame_depth(), 0)


if __name__ == "__main__":
    unittest.main()
