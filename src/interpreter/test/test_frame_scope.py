import unittest
from typing import Generator

from src.interpreter import PlannerInterpreter
from src.interpreter.control_flow import ControlRequest, EvalStream, GoRequest, eval_in_frame
from src.interpreter.env import Frame
from src.interpreter.functions.matching.core import match_bt
from src.interpreter.functions.subr.control import _emit_control
from src.interpreter.signals import PlannerFailure
from src.parser.ast.nodes import VarMode, VarRefNode


class TestFrameScope(unittest.TestCase):
    def setUp(self) -> None:
        self.interp = PlannerInterpreter()
        self.env = self.interp.env
        self.caller = self.env.push_frame(["X"], {"X": "OUTER"}, is_prog=True)
        self.local = Frame(declared={"X"}, bindings={"X": "INNER"})

    def assert_caller_active(self) -> None:
        self.assertEqual(self.env.frame_depth(), 1)
        self.assertIs(self.env._frames[0], self.caller)
        self.assertEqual(self.env.get_local("X"), "OUTER")

    def test_values_hide_frame_and_resume_restores_it(self) -> None:
        closed = []

        def body(frame: Frame) -> EvalStream:
            try:
                self.assertIs(self.env.resolve_local("X").frame, frame)
                yield "A"
                self.assertIs(self.env.resolve_local("X").frame, frame)
                yield "B"
            finally:
                closed.append(self.env.resolve_local("X").frame)

        gen = eval_in_frame(self.env, self.local, body)
        self.assertEqual(next(gen), "A")
        self.assert_caller_active()
        self.assertEqual(next(gen), "B")
        self.assert_caller_active()
        with self.assertRaises(StopIteration):
            next(gen)
        self.assertEqual(len(closed), 1)
        self.assertIs(closed[0], self.local)
        self.assert_caller_active()

    def test_close_keeps_effects_and_closes_child_before_removing_frame(self) -> None:
        mark = self.interp._trail.mark()
        closed = []

        def body(frame: Frame) -> EvalStream:
            try:
                self.interp._record_undo_local("X")
                self.env.set_local("X", "KEPT")
                yield "A"
            finally:
                closed.append(self.env.resolve_local("X").frame)

        gen = eval_in_frame(self.env, self.local, body)
        self.assertEqual(next(gen), "A")
        gen.close()
        self.assertIs(closed[0], self.local)
        self.assertEqual(self.local.bindings["X"], "KEPT")
        self.assertGreater(self.interp._trail.mark(), mark)
        self.assert_caller_active()
        self.interp._trail.undo_to(mark)
        self.assertEqual(self.local.bindings["X"], "INNER")
        self.assert_caller_active()

    def test_factory_error_does_not_leave_frame_active(self) -> None:
        def body(frame: Frame) -> EvalStream:
            self.assertIs(self.env.resolve_local("X").frame, frame)
            raise RuntimeError("factory failed")

        gen = eval_in_frame(self.env, self.local, body)
        with self.assertRaisesRegex(RuntimeError, "factory failed"):
            next(gen)
        self.assert_caller_active()

    def test_body_error_closes_child_inside_its_frame(self) -> None:
        closed = []

        def body(frame: Frame) -> EvalStream:
            try:
                yield "A"
                raise RuntimeError("body failed")
            finally:
                closed.append(self.env.resolve_local("X").frame)

        gen = eval_in_frame(self.env, self.local, body)
        self.assertEqual(next(gen), "A")
        with self.assertRaisesRegex(RuntimeError, "body failed"):
            next(gen)
        self.assertIs(closed[0], self.local)
        self.assert_caller_active()

    def test_control_request_restores_frames_before_child_close(self) -> None:
        closed = []
        request = GoRequest(self.caller, 0)

        def body(frame: Frame) -> EvalStream:
            try:
                yield from _emit_control(request, self.interp)
                self.assertIs(self.env.resolve_local("X").frame, frame)
                yield "RESUMED"
            finally:
                closed.append(self.env.resolve_local("X").frame)

        gen = eval_in_frame(self.env, self.local, body)
        self.assertIs(next(gen), request)
        self.assert_caller_active()
        gen.close()
        self.assertIs(closed.pop(), self.local)
        self.assert_caller_active()

        resumed = eval_in_frame(self.env, self.local, body)
        self.assertIs(next(resumed), request)
        self.assertEqual(next(resumed), "RESUMED")
        self.assert_caller_active()
        resumed.close()
        self.assertIs(closed.pop(), self.local)
        self.assert_caller_active()

    def test_matcher_preserves_boolean_return_and_undo_owner(self) -> None:
        mark = self.interp._trail.mark()

        def matcher() -> Generator[ControlRequest, None, bool]:
            with self.env.frame_scope(self.local):
                return (yield from match_bt(VarRefNode(VarMode.ASSIGN, "X"), "BOUND", self.interp))

        with self.assertRaises(StopIteration) as result:
            next(matcher())
        self.assertIs(result.exception.value, True)
        self.assertEqual(self.local.bindings["X"], "BOUND")
        self.assert_caller_active()
        self.interp._trail.undo_to(mark)
        self.assertEqual(self.local.bindings["X"], "INNER")
        self.assert_caller_active()

    def test_failure_removes_frame_without_swallowing_signal(self) -> None:
        failure = PlannerFailure("STOP", "OUT")
        with self.assertRaises(PlannerFailure) as caught:
            with self.env.frame_scope(self.local):
                raise failure
        self.assertIs(caught.exception, failure)
        self.assert_caller_active()

    def test_suspended_equal_frames_restore_in_original_order_after_error(self) -> None:
        middle = Frame()
        inner = Frame()
        with self.env.frame_scope(middle), self.env.frame_scope(inner):
            with self.assertRaises(RuntimeError):
                with self.env.suspend_frames(1):
                    self.assert_caller_active()
                    raise RuntimeError("continuation failed")
            self.assertIs(self.env._frames[0], self.caller)
            self.assertIs(self.env._frames[1], middle)
            self.assertIs(self.env._frames[2], inner)
        self.assert_caller_active()
