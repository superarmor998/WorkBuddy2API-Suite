"""内嵌网关运行时：在当前 Python 进程内启动 wb_proxy 运行时（不绑定任何 HTTP 端口）。

* 调用 wb_proxy 自身的 _apply_cli_overrides + _bootstrap_runtime，初始化账号池、调度器、
  价格刷新、凭证刷新、TLS 桥配置等全部运行时状态与后台线程。
* HTTP 层完全由外部统一服务器复用 wb_proxy.Handler 处理请求（见 suite/app.py）。
* stop() 负责按上游退出清理顺序停止后台任务、工作线程池并关闭存储。
"""

from __future__ import annotations

import os
import sys
import threading


class EmbeddedGatewayRuntime:
    def __init__(self, gateway_dir: str, accounts_dir: str, usage_dir: str,
                 panel_password: str = ""):
        self.gateway_dir = str(gateway_dir)
        self.accounts_dir = str(accounts_dir)
        self.usage_dir = str(usage_dir)
        self.panel_password = panel_password
        self.proxy_mod = None
        self.handler_cls = None
        self._started = False
        self._stopped = False
        self._lock = threading.RLock()

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            os.environ["PYTHONUTF8"] = "1"
            os.environ["WB_GATEWAY_ENGINE"] = "python"
            if self.gateway_dir not in sys.path:
                sys.path.insert(0, self.gateway_dir)

            import wb_proxy  # noqa: E402
            import wb_settings  # noqa: E402
            import wb_workers  # noqa: E402

            old_argv = sys.argv[:]
            argv = [
                "wb_proxy.py",
                "--host", "127.0.0.1",
                "--port", "8788",
                "--accounts-dir", self.accounts_dir,
                "--usage-dir", self.usage_dir,
            ]
            if self.panel_password:
                argv += ["--panel-password", self.panel_password]
            try:
                sys.argv = argv
                args = wb_proxy._parse_cli_args()
            finally:
                sys.argv = old_argv

            wb_proxy._apply_cli_overrides(args)
            wb_proxy._bootstrap_runtime(args)
            wb_workers.configure(
                wb_settings.load(wb_proxy.ACCOUNTS_DIR).get("python_workers", "auto"))

            self.proxy_mod = wb_proxy
            self.handler_cls = wb_proxy.Handler
            self._started = True

    def is_ready(self) -> bool:
        return self._started and not self._stopped and self.handler_cls is not None

    def stop(self) -> None:
        with self._lock:
            if self._stopped or not self._started:
                return
            self._stopped = True
        wb = self.proxy_mod
        try:
            feeder = getattr(wb, "DEVICE_TOKEN_FEEDER", None)
            if feeder is not None and hasattr(feeder, "stop"):
                feeder.stop()
        except Exception:
            pass
        try:
            wb._stop_wizard_writers()
        except Exception:
            pass
        try:
            import wb_workers
            wb_workers.stop()
        except Exception:
            pass
        try:
            import wb_gateway_supervisor
            wb_gateway_supervisor._close_storage(wb)
        except Exception:
            pass
