"""模块内部周期任务调度器（替代原 service.py 单线程串行 _loop）。

设计借鉴（详见 docs/SCHEDULER.md 证据清单）：
- ithtelab/workbuddy-manager：按领域拆分独立后台循环（冷却/续期/任务/清理互不阻塞）；
- linguo2625469 / misakano7545：防上一批未收尾叠加（单 job 单线程串行 + 非阻塞触发队列）、
  rearm 唤醒机制（trigger 事件立即唤醒等待中的 worker，配置变更即时重排）；
- misakano7545 runstamps.go / CangShui keepalive.go：补跑与最近执行结果原子落盘（重启不丢状态）；
- 88lin / CangShui：只针对瞬时错误的退避重试，活动关闭/确定性错误不盲目刷请求；
- astral-sh / DSH TimeSource：单调时钟算周期间隔防 NTP 跳变，停止信号即时取消等待。
"""

from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
from pathlib import Path

LOG = logging.getLogger("wb-modules.scheduler")


class _PeriodicJob:
    def __init__(self, name, title, interval_fn, startup_delay, fn, jitter_ratio, log):
        self.name = name
        self.title = title
        self.interval_fn = interval_fn
        self.startup_delay = startup_delay
        self.fn = fn
        self.jitter_ratio = jitter_ratio
        self.log = log

        self.lock = threading.Lock()       # 保护状态字段读写
        self.trigger_evt = threading.Event()
        self.thread = None

        self.running = False
        self.failures = 0
        self.run_count = 0
        self.success_count = 0
        self.last_start_wall = 0.0
        self.last_end_wall = 0.0
        self.last_ok = True
        self.last_status = "pending"
        self.last_error = ""
        self.last_duration_ms = 0.0
        self.last_reason = ""
        self.next_mono = time.monotonic() + startup_delay

    def interval(self):
        return max(0.05, float(self.interval_fn()))


class ModuleScheduler:
    """为模块内部维护任务提供独立调度（不涉及基座 /v1 推理与上游网关自身签到器）。"""

    def __init__(self, portal, jobs_override=None):
        self.portal = portal
        self.cfg = portal.cfg or {}
        self.store = portal.store
        self.log = portal.log
        self._stop = threading.Event()
        self._persist_lock = threading.Lock()
        self._last_persist = 0.0
        self._started_at = time.time()

        sched_cfg = self.cfg.get("scheduler") or {}
        self.jitter_ratio = max(0.0, min(0.5, float(sched_cfg.get("jitter_ratio", 0.1) or 0.1)))
        grace = max(0.0, float(sched_cfg.get("startup_grace_seconds", 5) or 5))
        self.grace = grace
        self.backoff_cap = max(60.0, float(sched_cfg.get("backoff_cap_seconds", 1800) or 1800))

        db_path = str(self.cfg.get("database") or getattr(self.store, "path", "") or "portal.db")
        self.state_path = Path(db_path).resolve().parent / "scheduler-state.json"

        usage_iv = float((self.cfg.get("usage") or {}).get("poll_seconds") or 60)
        quota_iv = float((self.cfg.get("quota") or {}).get("sync_seconds") or 60)
        model_iv = float((self.cfg.get("models") or {}).get("sync_seconds") or 600)
        chan_iv = max(15.0, float((self.cfg.get("channels") or {}).get("sync_seconds") or 60))

        from wbportal import entitlements, payments

        # (name, title, interval_fn, startup_delay, callable)
        specs = [
            ("entitlements", "权益周期与到期降级",
             lambda: 60.0, 15.0,
             lambda: (entitlements.apply_due_changes(self.store),
                      entitlements.expire_periods(self.store),
                      entitlements.expire_bonus_lots(self.store))),
            ("usage_sync", "网关用量归集",
             lambda: usage_iv, max(20.0, usage_iv + grace),
             lambda: self.portal.ingest_usage()),
            ("quota_sync", "用户配额同步到基座",
             lambda: quota_iv, max(25.0, quota_iv + grace + 2),
             lambda: self.portal.sync_quotas()),
            ("model_sync", "模型目录同步",
             lambda: model_iv, 90.0 + grace,
             lambda: self.portal.sync_models()),
            ("channel_sync", "渠道控制面同步",
             lambda: chan_iv, 60.0 + grace,
             lambda: self.portal.sync_channel_control()),
            ("order_close", "过期支付订单关闭",
             lambda: 60.0, 25.0 + grace,
             lambda: payments.close_expired_orders(self.store)),
            ("payment_reconcile", "支付对账（独立非阻塞 worker）",
             lambda: float(getattr(self.portal, "PAYMENT_RECONCILE_SECONDS", 300) or 300), 30.0 + grace,
             lambda: self._reconcile_once()),
            ("cleanup", "过期会话/验证码/审计清理",
             lambda: 3600.0, 120.0 + grace,
             lambda: (self.store.prune_sessions(), self.store.prune_codes(),
                      self.store.prune_audit(), self.store.prune_idempotency_records())),
        ]

        overrides = jobs_override or {}
        self.jobs = {}
        for name, title, iv_fn, delay, fn in specs:
            ov = overrides.get(name) or {}
            if "interval" in ov:
                fixed = float(ov["interval"])
                iv_fn = (lambda f=fixed: f)
            if "startup_delay" in ov:
                delay = float(ov["startup_delay"])
            jr = float(ov.get("jitter_ratio", self.jitter_ratio))
            if "fn" in ov:
                fn = ov["fn"]
            self.jobs[name] = _PeriodicJob(name, title, iv_fn, delay, fn, jr, self.log)

        self._restore_state()

    def _restore_state(self):
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            saved = raw.get("jobs") or {}
            for name, st in saved.items():
                job = self.jobs.get(name)
                if not job or not isinstance(st, dict):
                    continue
                job.last_start_wall = float(st.get("last_start_wall") or 0)
                job.last_end_wall = float(st.get("last_end_wall") or 0)
                job.last_ok = bool(st.get("last_ok", True))
                job.last_status = str(st.get("last_status") or "pending")
                job.last_error = str(st.get("last_error") or "")
                job.last_duration_ms = float(st.get("last_duration_ms") or 0)
                job.run_count = int(st.get("run_count") or 0)
                job.success_count = int(st.get("success_count") or 0)
        except Exception:
            pass

    def _persist_state(self, force=False):
        now_m = time.monotonic()
        if not force and now_m - self._last_persist < 3.0:
            return
        with self._persist_lock:
            if not force and now_m - self._last_persist < 3.0:
                return
            self._last_persist = now_m
            try:
                payload = {"version": 1, "updated_at": time.time(), "jobs": {}}
                for name, job in self.jobs.items():
                    with job.lock:
                        payload["jobs"][name] = {
                            "last_start_wall": job.last_start_wall,
                            "last_end_wall": job.last_end_wall,
                            "last_ok": job.last_ok,
                            "last_status": job.last_status,
                            "last_error": job.last_error[:300],
                            "last_duration_ms": job.last_duration_ms,
                            "run_count": job.run_count,
                            "success_count": job.success_count,
                        }
                tmp = self.state_path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(str(tmp), str(self.state_path))
            except Exception as exc:
                LOG.debug("定时任务状态落盘跳过：%s", exc)

    def start(self):
        for job in self.jobs.values():
            if job.thread is not None and job.thread.is_alive():
                continue
            t = threading.Thread(target=self._worker, args=(job,),
                                 name="wb-job-%s" % job.name, daemon=True)
            job.thread = t
            t.start()
        self._persist_state(force=True)

    def stop(self, timeout=3.0):
        self._stop.set()
        threads = [j.thread for j in self.jobs.values() if j.thread is not None]
        for j in self.jobs.values():
            j.trigger_evt.set()
        for t in threads:
            t.join(timeout=timeout)
        self._persist_state(force=True)

    def trigger(self, name):
        job = self.jobs.get(str(name or ""))
        if job is None:
            return None
        with job.lock:
            if job.running or job.trigger_evt.is_set():
                return False
            job.trigger_evt.set()
            return True

    def _reconcile_once(self):
        started = self.portal._start_payment_reconcile()
        if not started:
            # 上一轮对账仍在跑：视为跳过而非失败（非阻塞锁保护）
            LOG.debug("上一轮支付对账未结束，本轮跳过")

    def _worker(self, job):
        while not self._stop.is_set():
            with job.lock:
                next_m = job.next_mono
            now_m = time.monotonic()
            remain = next_m - now_m
            if remain > 0:
                job.trigger_evt.wait(remain)
            if self._stop.is_set():
                return
            manual = job.trigger_evt.is_set()
            job.trigger_evt.clear()
            try:
                self._run_once(job, manual=manual)
            finally:
                # 无论任务或日志环节发生什么意外，都必须推进下一轮时间并存活
                with job.lock:
                    iv = job.interval()
                    if job.last_ok:
                        job.failures = 0
                        ratio = job.jitter_ratio
                        factor = random.uniform(1.0 - ratio, 1.0 + ratio) if ratio > 0 else 1.0
                        delay = iv * factor
                    else:
                        base = min(iv * 0.5, 300.0)
                        min_floor = min(10.0, iv)
                        delay = min(self.backoff_cap, max(min_floor, base * job.failures))
                        ratio = job.jitter_ratio
                        if ratio > 0:
                            delay *= random.uniform(1.0, 1.0 + ratio)
                    job.next_mono = time.monotonic() + max(0.1, delay)
                try:
                    self._persist_state(force=False)
                except Exception:
                    pass

    def _run_once(self, job, manual=False):
        with job.lock:
            if job.running:
                return
            job.running = True
            job.run_count += 1
            job.last_start_wall = time.time()
            job.last_reason = "manual" if manual else "schedule"
            job.last_status = "running"
        t0 = time.monotonic()
        ok, err_msg = True, ""
        try:
            job.fn()
        except Exception as exc:
            ok = False
            err_msg = "%s: %s" % (type(exc).__name__, str(exc)[:200])
        dur_ms = (time.monotonic() - t0) * 1000.0
        with job.lock:
            job.running = False
            job.last_end_wall = time.time()
            job.last_ok = ok
            job.last_duration_ms = round(dur_ms, 1)
            job.last_status = "success" if ok else "failed"
            job.last_error = err_msg
            if ok:
                job.success_count += 1
                job.failures = 0
            else:
                job.failures += 1
            failures_now = job.failures
        if ok:
            try:
                self.log("定时任务[%s]完成（%s，%.0fms）" % (job.name, job.last_reason, dur_ms))
            except Exception:
                pass
        else:
            # 连续失败降频记 WARN，避免上游故障期间每分钟刷屏
            if failures_now <= 3 or failures_now % 5 == 0:
                try:
                    self.log("定时任务[%s]失败（连续 %d 次，将退避重试）：%s" % (job.name, failures_now, err_msg),
                             level="WARN")
                except Exception:
                    pass

    def status(self):
        jobs_out = []
        now_m = time.monotonic()
        for job in self.jobs.values():
            with job.lock:
                jobs_out.append({
                    "name": job.name,
                    "title": job.title,
                    "running": job.running,
                    "status": job.last_status,
                    "interval_seconds": round(job.interval(), 1),
                    "run_count": job.run_count,
                    "success_count": job.success_count,
                    "consecutive_failures": job.failures,
                    "last_start_at": job.last_start_wall or None,
                    "last_end_at": job.last_end_wall or None,
                    "last_duration_ms": job.last_duration_ms,
                    "last_error": job.last_error,
                    "last_reason": job.last_reason,
                    "next_in_seconds": max(0, round(job.next_mono - now_m, 1)),
                })
        return {
            "running": any(j.thread and j.thread.is_alive() for j in self.jobs.values()),
            "started_at": self._started_at,
            "jitter_ratio": self.jitter_ratio,
            "jobs": jobs_out,
        }
