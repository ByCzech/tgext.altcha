"""Optional integration tests exercising TG2, TW2 and real form validation."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest


def installed(name):
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:
        return False


@unittest.skipUnless(installed("tw2.core") and installed("tw2.forms"), "TW2 is optional")
class TW2WSGITests(unittest.TestCase):
    def run_engine(self, engine, package=None, csp=False):
        if not installed(package or engine):
            self.skipTest("optional template engine not installed")
        root = Path(__file__).resolve().parent.parent
        result = subprocess.run(
            [sys.executable, str(root / "tests/tw2_integration_scenarios.py"), engine] +
            (["--csp"] if csp else []),
            cwd=root, env={**os.environ, "PYTHONPATH": str(root)},
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_kajiki(self):
        self.run_engine("kajiki")

    def test_kajiki_csp_fixture(self):
        self.run_engine("kajiki", csp=True)

    def test_genshi(self):
        self.run_engine("genshi")

    def test_mako(self):
        self.run_engine("mako")

    def test_jinja(self):
        self.run_engine("jinja", "jinja2")
