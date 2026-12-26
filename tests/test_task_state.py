# SPDX-License-Identifier: Apache-2.0
import tempfile
import unittest
from pathlib import Path

from gateway.task_state import TaskStateStore, WorkerFsm


class TaskStateTest(unittest.TestCase):
    def test_plan_verifier_only_and_steering_anti_resurrection(self):
        with tempfile.TemporaryDirectory() as td:
            st = TaskStateStore(persist_dir=td)
            st.init_plan("t1", "Ship v2", [{"id": "s1", "description": "Run tests", "verify_check": "exit 0"}])
            with self.assertRaises(PermissionError):
                st.verify_plan_step("t1", "s1", "ok", caller="worker")
            with self.assertRaises(ValueError):
                st.verify_plan_step("t1", "s1", "   ", caller="verifier")
            p = st.verify_plan_step("t1", "s1", "10/10 pass", caller="verifier")
            self.assertTrue(p["steps"][0]["passes"])

            s1 = st.append_steering("t1", mode="constrain", instruction="Keep Gemini OFF")
            s2 = st.append_steering("t1", mode="interrupt", instruction="Check logs")
            st.resolve_steering("t1", s1["steer_id"], "completed", "verified off")
            active = st.active_steering("t1")
            self.assertEqual([x["steer_id"] for x in active], [s2["steer_id"]])
            self.assertTrue((Path(td) / "tasks" / "t1" / "plan.json").exists())

            ho = st.write_handoff("qa", mode="patch", conclusions=["All green"], sha="abc123")
            self.assertEqual(ho["path"], "handoffs/qa/notes.md")
            self.assertTrue((Path(td) / ho["path"]).exists())

    def test_worker_fsm_blocks_illegal_jump(self):
        fsm = WorkerFsm()
        fsm.transition("ONBOARDING")
        fsm.transition("EXECUTING")
        fsm.transition("VERIFYING")
        fsm.transition("COMPLETED")
        with self.assertRaises(ValueError):
            fsm.transition("EXECUTING")


if __name__ == "__main__":
    unittest.main()
