from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wbportal.scheduler import ModuleScheduler  # noqa: E402


class _StubStore:
    def prune_sessions(self):
        pass

    def prune_codes(self):
        pass

    def prune_audit(self):
        pass

    def prune_idempotency_records(self):
        pass


class _StubPortal:
    def __init__(self, tmp):
        self.cfg = {
            "database": str(Path(tmp) / "portal.db"),
            "scheduler": {"jitter_ratio": 0.0, "startup_grace_seconds": 0, "backoff_cap_seconds": 2.0},
            "usage": {"poll_seconds": 60},
            "quota": {"sync_seconds": 60},
            "models": {"sync_seconds": 600},
        }
        self.store = _StubStore()
        self.PAYMENT_RECONCILE_SECONDS = 300
        self.logs = []

    def log(self, message, level="INFO"):
        # 严格对齐 bridge.py 中 portal_log(message, level="INFO") 的真实签名，禁止位置可变参
        self.logs.append((level, str(message)))

    def _start_payment_reconcile(self):
        return True

    def ingest_usage(self):
        pass

    def sync_quotas(self):
        pass

    def sync_models(self):
        pass

    def sync_channel_control(self):
        pass


class ModuleSchedulerTest(unittest.TestCase):
    def test_jobs_isolated_and_do_not_block_each_other(self):
        with tempfile.TemporaryDirectory() as tmp:
            portal = _StubPortal(tmp)
            slow_done = threading.Event()
            fast_ran = threading.Event()

            def slow_fn():
                time.sleep(0.9)
                slow_done.set()

            overrides = {}
            for i, name in enumerate(list(ModuleScheduler(portal, jobs_override={"cleanup": {"fn": lambda: None, "startup_delay": 10, "interval": 10}}).jobs.keys())):
                overrides[name] = {"fn": (lambda: None), "startup_delay": 10, "interval": 10}
            overrides["model_sync"] = {"fn": slow_fn, "startup_delay": 0.05, "interval": 10}
            overrides["usage_sync"] = {"fn": lambda: fast_ran.set(), "startup_delay": 0.1, "interval": 10}

            sched = ModuleScheduler(portal, jobs_override=overrides)
            t0 = time.monotonic()
            sched.start()
            try:
                self.assertTrue(fast_ran.wait(timeout=0.7), "慢任务运行期间其它任务必须能并行完成（无队头阻塞）")
                self.assertFalse(slow_done.is_set(), "慢任务仍在执行中")
                self.assertTrue(slow_done.wait(timeout=1.5))
            finally:
                sched.stop()
            self.assertLess(time.monotonic() - t0, 5.0)

    def test_manual_trigger_and_no_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            portal = _StubPortal(tmp)
            count = {"n": 0}
            running_now = {"n": 0, "max": 0}

            def fn():
                running_now["n"] += 1
                running_now["max"] = max(running_now["max"], running_now["n"])
                time.sleep(0.25)
                running_now["n"] -= 1
                count["n"] += 1

            names = list(ModuleScheduler(portal).jobs.keys())
            overrides = {n: {"fn": lambda: None, "startup_delay": 10, "interval": 10} for n in names}
            overrides["cleanup"] = {"fn": fn, "startup_delay": 10, "interval": 10}
            sched = ModuleScheduler(portal, jobs_override=overrides)
            sched.start()
            try:
                time.sleep(0.05)
                self.assertTrue(sched.trigger("cleanup"))
                time.sleep(0.05)
                # 运行中再次 trigger 必须拒绝，防止并发叠加
                self.assertFalse(sched.trigger("cleanup"))
                deadline = time.time() + 3
                while count["n"] < 1 and time.time() < deadline:
                    time.sleep(0.05)
                self.assertGreaterEqual(count["n"], 1)
                self.assertEqual(running_now["max"], 1, "同一任务绝不能并发自我重叠")
            finally:
                sched.stop()

    def test_failure_backoff_and_recovery_resets(self):
        with tempfile.TemporaryDirectory() as tmp:
            portal = _StubPortal(tmp)
            calls = {"n": 0}

            def flaky():
                calls["n"] += 1
                if calls["n"] <= 2:
                    raise RuntimeError("boom-" + str(calls["n"]))

            names = list(ModuleScheduler(portal).jobs.keys())
            overrides = {n: {"fn": lambda: None, "startup_delay": 10, "interval": 10} for n in names}
            # interval 0.4s，backoff_cap 2s -> 失败后首次退避 <=0.2s+2s，重试成功
            overrides["cleanup"] = {"fn": flaky, "startup_delay": 0.05, "interval": 0.4, "jitter_ratio": 0.0}
            portal.cfg["scheduler"]["backoff_cap_seconds"] = 2.0
            sched = ModuleScheduler(portal, jobs_override=overrides)
            sched.start()
            try:
                deadline = time.time() + 4.0
                while time.time() < deadline:
                    st = sched.status()
                    j = [x for x in st["jobs"] if x["name"] == "cleanup"][0]
                    if j["status"] == "success" and calls["n"] >= 3:
                        break
                    time.sleep(0.05)
                j = [x for x in sched.status()["jobs"] if x["name"] == "cleanup"][0]
                self.assertGreaterEqual(j["run_count"], 3, "失败后必须在长周期到来前退避重试")
                self.assertEqual(j["status"], "success")
                self.assertEqual(j["consecutive_failures"], 0)
                self.assertTrue(Path(tmp, "scheduler-state.json").is_file(), "状态必须落盘 scheduler-state.json")
            finally:
                sched.stop()


if __name__ == "__main__":
    unittest.main()
