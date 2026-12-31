"""WorkBuddy2API-Suite 一体化启动入口（容器 PID 1 / 本地直跑）。

用法：
  python -m suite.entrypoint --config suite.json
  python -m suite.entrypoint --data-dir ./runtime --check
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite import __version__  # noqa: E402
from suite.bootstrap import prepare_runtime  # noqa: E402
from suite.config import SuiteConfigError, load_config  # noqa: E402
from suite.supervisor import Supervisor  # noqa: E402


def _setup_logging() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="WorkBuddy2API-Suite 一体化编排器")
    parser.add_argument("--version", action="store_true", help="打印版本后退出")
    parser.add_argument("--config", default=None, help="suite.json 路径")
    parser.add_argument("--data-dir", default=None, help="持久化数据目录")
    parser.add_argument("--check", action="store_true", help="只校验配置与目录，不启动进程")
    args = parser.parse_args(argv)

    _setup_logging()
    if args.version:
        print(__version__)
        return 0

    try:
        cfg = load_config(args.config, args.data_dir)
    except SuiteConfigError as exc:
        print("配置错误：%s" % exc, file=sys.stderr)
        return 2

    gw_dir = Path(cfg["gateway_dir"])
    portal_dir = Path(cfg["portal_dir"])
    if not (gw_dir / "wb_upgrade.py").is_file():
        print("网关目录无效（缺 wb_upgrade.py）：%s" % gw_dir, file=sys.stderr)
        return 2
    if not (portal_dir / "run.py").is_file():
        print("门户目录无效（缺 run.py）：%s" % portal_dir, file=sys.stderr)
        return 2

    if args.check:
        print("CHECK OK " + json.dumps({
            "version": __version__,
            "portal": "%s:%s" % (cfg["portal_host"], cfg["portal_port"]),
            "gateway": "%s:%s" % (cfg["gateway_host"], cfg["gateway_port"]),
            "engine": cfg["gateway_engine"],
            "usage_mode": cfg["usage_mode"],
            "data_dir": cfg["data_dir"],
        }, ensure_ascii=False))
        return 0

    try:
        layout, envs, portal_config_path = prepare_runtime(cfg)
    except Exception as exc:
        logging.getLogger("wb-suite").error("初始化失败：%s", exc)
        return 2

    return Supervisor(cfg, layout, envs, portal_config_path).run()


if __name__ == "__main__":
    sys.exit(main())
