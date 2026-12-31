from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from suite.config import SuiteConfigError, load_config


class SuiteConfigTest(unittest.TestCase):
    def test_defaults_and_data_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(data_dir=tmp)
            self.assertEqual(cfg["portal_port"], 8090)
            self.assertEqual(cfg["gateway_port"], 8788)
            self.assertEqual(cfg["usage_mode"], "portal")
            self.assertEqual(cfg["gateway_engine"], "python")
            self.assertEqual(Path(cfg["data_dir"]), Path(tmp).resolve())
            self.assertTrue(Path(cfg["gateway_dir"]).joinpath("wb_upgrade.py").is_file())
            self.assertTrue(Path(cfg["portal_dir"]).joinpath("run.py").is_file())

    def test_json_and_env_priority_and_relative_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf_dir = Path(tmp) / "conf"
            conf_dir.mkdir()
            conf_file = conf_dir / "suite.json"
            conf_file.write_text(json.dumps({
                "portal_port": 18091,
                "data_dir": "./data-rel",
                "usage_mode": "http",
            }), encoding="utf-8")
            env = {"SUITE_PORTAL_PORT": "18092"}
            with mock.patch.dict(os.environ, env, clear=False):
                cfg = load_config(str(conf_file))
            self.assertEqual(cfg["portal_port"], 18092)
            self.assertEqual(cfg["usage_mode"], "http")
            self.assertEqual(Path(cfg["data_dir"]),
                             (conf_dir / "data-rel").resolve())

    def test_invalid_values_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SuiteConfigError):
                load_config(data_dir=tmp) if False else self._load_port(tmp, 8788)
            with self.assertRaises(SuiteConfigError):
                self._load_port(tmp, 0)

    @staticmethod
    def _load_port(tmp, port):
        env = {"SUITE_PORTAL_PORT": str(port)}
        with mock.patch.dict(os.environ, env, clear=False):
            return load_config(data_dir=tmp)


if __name__ == "__main__":
    unittest.main()
