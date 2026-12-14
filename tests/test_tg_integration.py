"""Real WSGI integration tests using the declared TG2 dependencies."""

import os
from pathlib import Path
import subprocess
import sys
import unittest


class TGIntegrationTests(unittest.TestCase):
    def run_scenario(self, scenario):
        root = Path(__file__).resolve().parent.parent
        script = root / "tests/tg_integration_scenarios.py"
        result = subprocess.run(
            [sys.executable, str(script), scenario],
            cwd=root,
            env={**os.environ, "PYTHONPATH": str(root)},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_modern_wsgi_application(self):
        self.run_scenario("modern")

    def test_legacy_wsgi_application_with_custom_mount(self):
        self.run_scenario("legacy")

    def test_default_difficulty_in_wsgi_application(self):
        self.run_scenario("defaults")

    def test_multiple_modern_applications(self):
        self.run_scenario("multi")

    def test_multiple_legacy_applications(self):
        self.run_scenario("multi_legacy")

    def test_modern_invalid_configuration_aborts_startup(self):
        self.run_scenario("bad_modern")

    def test_legacy_invalid_configuration_aborts_startup(self):
        self.run_scenario("bad_legacy")

    def test_storage_initialization_failure_aborts_startup(self):
        self.run_scenario("bad_storage")


if __name__ == "__main__":
    unittest.main()
