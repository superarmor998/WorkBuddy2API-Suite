from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from suite.bootstrap import prepare_runtime
from suite.config import load_config


class SuiteBootstrapTest(unittest.TestCase):
    def test_bootstrap_writes_config_and_password_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(data_dir=tmp)
            cfg["admin"]["password"] = "TestOnly#Pass2026"
            cfg["gateway"]["panel_password"] = "SuitePanel#2026Strong!"
            layout, envs, portal_cfg_path = prepare_runtime(cfg)

            self.assertTrue(portal_cfg_path.is_file())
            text = portal_cfg_path.read_text(encoding="utf-8")
            pcfg = json.loads(text)
            # 明文的网关面板口令与 TOTP 密钥绝不写进配置文件
            self.assertNotIn("SuitePanel#2026Strong!", text)
            self.assertNotIn(envs["portal"]["WB_PORTAL_TOTP_KEY"], text)
            self.assertEqual(pcfg["gateway"]["panel_password_env"], "WB_PANEL_PASSWORD")
            self.assertEqual(envs["portal"]["WB_PANEL_PASSWORD"], "SuitePanel#2026Strong!")
            self.assertEqual(envs["portal"]["WB_ADMIN_PASSWORD"], "TestOnly#Pass2026")

            # 网关 accounts/settings.json 已写入可验证的 PBKDF2 哈希
            sys.path.insert(0, str(Path(cfg["gateway_dir"])))
            try:
                import wb_settings
                accounts = str(layout["accounts"])
                self.assertTrue(
                    wb_settings.verify_panel_password(accounts, "SuitePanel#2026Strong!"))
                self.assertFalse(wb_settings.verify_panel_password(accounts, "wrong-password"))
            finally:
                sys.path.remove(str(Path(cfg["gateway_dir"])))


if __name__ == "__main__":
    unittest.main()
