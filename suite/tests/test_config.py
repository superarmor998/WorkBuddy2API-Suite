from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from suite.config import SuiteConfigError, load_config


class SuiteConfigTest(unittest.TestCase):
    def test_defaults_single_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(data_dir=tmp)
            self.assertEqual(cfg["port"], 8090)
            self.assertEqual(cfg["host"], "0.0.0.0")
            self.assertNotIn("gateway_port", cfg)
            self.assertEqual(Path(cfg["data_dir"]), Path(tmp).resolve())
            self.assertTrue(Path(cfg["gateway_dir"]).joinpath("wb_embedded.py").is_file())
            self.assertTrue(Path(cfg["portal_dir"]).joinpath("run.py").is_file())

    def test_json_env_priority_and_relative_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf_dir = Path(tmp) / "conf"
            conf_dir.mkdir()
            conf_file = conf_dir / "suite.json"
            conf_file.write_text(json.dumps({
                "port": 18091, "data_dir": "./data-rel",
            }), encoding="utf-8")
            with mock.patch.dict(os.environ, {"SUITE_PORT": "18092"}, clear=False):
                cfg = load_config(str(conf_file))
            self.assertEqual(cfg["port"], 18092)
            self.assertEqual(Path(cfg["data_dir"]), (conf_dir / "data-rel").resolve())

    def test_invalid_port_rejected(self):
        for port in (0, 70000, -1):
            with tempfile.TemporaryDirectory() as tmp:
                with mock.patch.dict(os.environ, {"SUITE_PORT": str(port)}, clear=False):
                    with self.assertRaises(SuiteConfigError):
                        load_config(data_dir=tmp)


if __name__ == "__main__":
    unittest.main()
