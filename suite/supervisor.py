"""一体化进程守护：拉起并看护网关与门户，健康门控启动顺序，优雅停机。

* 先起网关并等 /health 就绪，再起门户，避免门户首次 bootstrap 打空。
* 两个子进程各自独立写 <data_dir>/logs/<name>.log（无管道缓冲打满死锁风险），
  退出时把尾部日志回显给 supervisor stdout（docker logs 可见）。
* 网关进程树（wb_upgrade.py → wb_proxy.py / wb-gateway）放进独立进程组，
  停机按进程组回收，杜绝孤儿进程占用 8788 端口。
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

LOG = logging.getLogger("wb-suite.supervisor")

# 回环健康检查绝不走 HTTP_PROXY / 系统代理，避免本地代理不可用时误判服务未就绪。
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_GW_READY_TIMEOUT = 90.0
_GW_HEALTH_TIMEOUT = 4.0
_SHUTDOWN_GRACE = 25.0


def _http_ok(url: str, timeout: float = _GW_HEALTH_TIMEOUT,
             allow_degraded: bool = False) -> bool:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
            return int(getattr(resp, "status", 200)) == 200
    except urllib.error.HTTPError as exc:
        # Go 引擎号池未就绪时 /health 返回 503，但进程本身已经在正常监听。
        return allow_degraded and int(exc.code or 0) == 503
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _loopback_port_host(bind_host: str) -> str:
    host = str(bind_host or "").strip()
    if host in ("0.0.0.0", "::", "[::]", ""):
        return "127.0.0.1"
    return host


class ChildSpec:
    def __init__(self, name: str, argv: List[str], cwd: str, env: Dict[str, str],
                 log_path: Path, health_url: str):
        self.name = name
        self.argv = argv
        self.cwd = cwd
        self.env = env
        self.log_path = log_path
        self.health_url = health_url
        self.proc: Optional[subprocess.Popen] = None
        self._log_handle = None
        self.restarts = 0
        self.backoff = 1.0
        self.next_restart_at = 0.0
        self.started_at = 0.0
        self.healthy = False


class Supervisor:
    def __init__(self, cfg: Dict[str, Any], layout: Dict[str, Path],
                 envs: Dict[str, Dict[str, str]], portal_config_path: Path):
        self.cfg = cfg
        self.layout = layout
        self.portal_config_path = portal_config_path
        self.stop_requested = False

        gw_host = str(cfg["gateway_host"])
        gw_port = int(cfg["gateway_port"])
        gw_portal_host = _loopback_port_host(gw_host)
        gateway_dir = Path(cfg["gateway_dir"])
        portal_dir = Path(cfg["portal_dir"])

        gw_argv = [
            sys.executable, "-X", "utf8", "-u",
            str(gateway_dir / "wb_upgrade.py"),
            "--port", str(gw_port),
            "--accounts-dir", str(layout["accounts"]),
            "--usage-dir", str(layout["usage"]),
        ]
        if gw_host not in ("127.0.0.1", "localhost", "::1"):
            gw_argv.append("--lan")

        portal_argv = [
            sys.executable, "-X", "utf8", "-u",
            str(portal_dir / "run.py"),
            "--config", str(self.portal_config_path),
        ]

        self.specs: Dict[str, ChildSpec] = {
            "gateway": ChildSpec(
                "gateway", gw_argv, str(gateway_dir), envs["gateway"],
                layout["logs"] / "gateway.log",
                "http://%s:%d/health" % (gw_portal_host, gw_port)),
            "portal": ChildSpec(
                "portal", portal_argv, str(portal_dir), envs["portal"],
                layout["logs"] / "portal.log",
                "http://127.0.0.1:%d/api/health" % int(cfg["portal_port"])),
        }
        self.status_path = layout["logs"] / "supervisor-status.json"

    # ------------------------------------------------------------ 进程管理

    def _open_log(self, spec: ChildSpec):
        handle = open(str(spec.log_path), "ab", buffering=0)
        handle.write(("\n=== %s starting at %.3f ===\n" % (spec.name, time.time())).encode("utf-8"))
        return handle

    def _start_one(self, spec: ChildSpec) -> None:
        handle = self._open_log(spec)
        kwargs: Dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        try:
            proc = subprocess.Popen(
                spec.argv, cwd=spec.cwd, env=spec.env,
                stdout=handle, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, close_fds=True, **kwargs)
        except Exception:
            handle.close()
            raise
        spec._log_handle = handle
        spec.proc = proc
        spec.started_at = time.time()
        LOG.info("已启动 %s（pid=%d）", spec.name, proc.pid)

    def _tail_log(self, path: Path, lines: int = 20) -> str:
        try:
            data = path.read_bytes()
        except OSError:
            return ""
        if len(data) > 65536:
            data = data[-65536:]
        return "\n".join(data.decode("utf-8", "replace").splitlines()[-lines:])

    def _reap_dead(self, spec: ChildSpec) -> None:
        code = spec.proc.returncode if spec.proc is not None else None
        LOG.warning("%s 已退出（code=%s），进入退避重启", spec.name, code)
        tail = self._tail_log(spec.log_path)
        if tail:
            for line in tail.splitlines():
                LOG.info("[%s] %s", spec.name, line)
        if spec._log_handle is not None:
            try:
                spec._log_handle.close()
            except OSError:
                pass
            spec._log_handle = None
        spec.proc = None
        spec.healthy = False
        spec.restarts += 1
        # 运行超过 5 分钟的进程崩溃后重置退避为 1s；连续秒退指数退避封顶 30s。
        if time.time() - spec.started_at > 300:
            spec.backoff = 1.0
        else:
            spec.backoff = min(30.0, spec.backoff * 2 if spec.restarts > 1 else 1.0)
        spec.next_restart_at = time.time() + spec.backoff

    def _tick_spec(self, spec: ChildSpec) -> None:
        if spec.proc is None:
            if time.time() >= spec.next_restart_at and not self.stop_requested:
                self._start_one(spec)
            return
        if spec.proc.poll() is not None:
            self._reap_dead(spec)
            return

    # ------------------------------------------------------------ 停机

    def _stop_one(self, spec: ChildSpec) -> None:
        proc = spec.proc
        if proc is None:
            return
        pid = proc.pid
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               capture_output=True, timeout=15)
            else:
                os.killpg(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            pass

        deadline = time.time() + _SHUTDOWN_GRACE
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            time.sleep(0.2)
        if proc.poll() is None:
            LOG.warning("%s 超过优雅停机时间，强制结束进程组", spec.name)
            try:
                if os.name != "nt":
                    os.killpg(pid, signal.SIGKILL)
                else:
                    proc.kill()
            except OSError:
                pass
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        if spec._log_handle is not None:
            try:
                spec._log_handle.close()
            except OSError:
                pass
            spec._log_handle = None
        spec.proc = None
        spec.healthy = False

    def shutdown(self) -> None:
        self.stop_requested = True
        # 先停门户（停止新流量进入），再停网关。
        for name in ("portal", "gateway"):
            self._stop_one(self.specs[name])
        self._write_status()

    def _handle_signal(self, signum, frame) -> None:
        LOG.info("收到退出信号 %s，开始优雅停机", signum)
        self.stop_requested = True

    # ------------------------------------------------------------ 状态

    def _write_status(self) -> None:
        payload = {
            "at": time.time(),
            "stopping": self.stop_requested,
            "services": {},
        }
        for name, spec in self.specs.items():
            payload["services"][name] = {
                "running": spec.proc is not None and spec.proc.poll() is None,
                "pid": spec.proc.pid if spec.proc is not None else None,
                "healthy": spec.healthy,
                "restarts": spec.restarts,
                "started_at": spec.started_at or None,
            }
        tmp = self.status_path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(str(tmp), str(self.status_path))
        except OSError:
            pass

    def _probe_health(self, spec: ChildSpec) -> None:
        if spec.proc is None or spec.proc.poll() is not None:
            spec.healthy = False
            return
        ok = _http_ok(spec.health_url, allow_degraded=(spec.name == "gateway"))
        if ok and not spec.healthy:
            LOG.info("%s 健康检查通过（%s）", spec.name, spec.health_url)
        spec.healthy = ok

    # ------------------------------------------------------------ 主循环

    def run(self) -> int:
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(sig, self._handle_signal)
            except (ValueError, OSError):
                pass

        try:
            gw = self.specs["gateway"]
            self._start_one(gw)
            LOG.info("等待网关就绪：%s", gw.health_url)
            deadline = time.time() + _GW_READY_TIMEOUT
            gw_ready = False
            while time.time() < deadline and not self.stop_requested:
                self._tick_spec(gw)
                if _http_ok(gw.health_url, allow_degraded=True):
                    gw_ready = True
                    gw.healthy = True
                    break
                time.sleep(1.0)
            if not gw_ready:
                LOG.error("网关 %d 秒内未就绪", int(_GW_READY_TIMEOUT))
                self.shutdown()
                return 2

            self._start_one(self.specs["portal"])
            last_health = 0.0
            while not self.stop_requested:
                for spec in self.specs.values():
                    self._tick_spec(spec)
                now = time.time()
                if now - last_health >= 5.0:
                    for spec in self.specs.values():
                        self._probe_health(spec)
                    self._write_status()
                    last_health = now
                time.sleep(0.5)
            return 0
        finally:
            self.shutdown()
