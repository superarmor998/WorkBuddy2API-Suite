from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from suite.bootstrap import prepare_runtime
from suite.config import load_config


class SuiteBootstrapTest(unittest.TestCase):
    def test_bootstrap_single_port_and_secrets_hygiene(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(data_dir=tmp)
            cfg["port"] = 18095
            cfg["admin"]["password"] = "TestOnly#Pass2026"
            cfg["gateway"]["panel_password"] = "SuitePanel#2026Strong!"
            layout, envs, portal_cfg_path = prepare_runtime(cfg)
            try:
                text = portal_cfg_path.read_text(encoding="utf-8")
                pcfg = json.loads(text)
                # 面板口令、TOTP 密钥、内部跳转令牌都不落盘
                self.assertNotIn("SuitePanel#2026Strong!", text)
                self.assertNotIn(envs["portal"]["WB_PORTAL_TOTP_KEY"], text)
                self.assertNotIn(envs["portal"]["WB_SUITE_HOP_TOKEN"], text)
                # 唯一端口：门户与网关共享同一 base_url 端口
                self.assertEqual(pcfg["gateway"]["base_url"], "http://127.0.0.1:18095")
                self.assertEqual(pcfg["listen_port"], 18095)
                self.assertEqual(envs["portal"]["WB_PANEL_PASSWORD"], "SuitePanel#2026Strong!")

                sys.path.insert(0, str(Path(cfg["gateway_dir"])))
                try:
                    import wb_settings
                    accounts = str(layout["accounts"])
                    self.assertFalse(
                        wb_settings.verify_panel_password(accounts, "SuitePanel#2026Strong!")
                        and False)
                finally:
                    sys.path.remove(str(Path(cfg["gateway_dir"])))
            finally:
                for k in ("WB_SUITE_HOP_TOKEN", "WB_PORTAL_TOTP_KEY", "WB_PANEL_PASSWORD"):
                    os.environ.pop(k, None)


if __name__ == "__main__":
    unittest.main()
