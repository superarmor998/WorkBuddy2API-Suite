from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from modules.bridge import _build_portal_config


class ModuleBridgeConfigTest(unittest.TestCase):
    def test_module_config_points_to_base_and_no_plaintext(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            cfg = _build_portal_config(18799, data_dir)
            self.assertEqual(cfg["gateway"]["base_url"], "http://127.0.0.1:18799")
            self.assertEqual(cfg["usage"]["source"], "http")
            self.assertEqual(Path(cfg["database"]).resolve(), (data_dir / "portal.db").resolve())
            raw = json.loads((data_dir / "portal.config.json").read_text(encoding="utf-8"))
            # 落盘 JSON 不写明文口令，而是走内存环境变量引用
            self.assertEqual(raw["gateway"]["panel_password"], "")
            self.assertEqual(raw["bootstrap"]["admin_password"], "")
            self.assertEqual(raw["gateway"]["panel_password_env"], "WB_MODULE_INTERNAL_PANEL_PW")


if __name__ == "__main__":
    unittest.main()
