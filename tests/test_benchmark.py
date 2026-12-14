"""Benchmark data generation and reporting regressions (not browser tests)."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import altcha

from benchmarks.generate import ASSETS, generate


ROOT = Path(__file__).resolve().parent.parent


class BenchmarkTests(unittest.TestCase):
    def generate(self, output):
        with redirect_stdout(io.StringIO()):
            return generate(output, algorithm="PBKDF2/SHA-256",
                            costs=(10, 20), work=(100, 200),
                            samples=2, server_samples=2)

    def test_static_manifest_and_assets(self):
        with TemporaryDirectory() as root:
            output = Path(root) / "benchmark"
            manifest = self.generate(output)
            self.assertEqual(json.loads((output / "manifest.json").read_text()), manifest)
            self.assertEqual(len(manifest["cases"]), 8)
            self.assertEqual(len({x["id"] for x in manifest["cases"]}), 8)
            for entry in manifest["cases"]:
                self.assertEqual(entry["cost"] * (entry["counter"] + 1), entry["work_target"])
                challenge = altcha.Challenge.from_dict(entry["challenge"])
                self.assertTrue(challenge.signature)
                solution = altcha.solve_challenge(challenge, counter_start=entry["counter"])
                self.assertEqual(solution.counter, entry["counter"])
            for entry in manifest["server"]["measurements"]:
                self.assertEqual(len(entry["issue_ms"]), 2)
                self.assertEqual(len(entry["verify_ms"]), 2)
            self.assertEqual(
                (output / "widget.js").read_bytes(),
                (ASSETS / "altcha/main/altcha.i18n.min.js").read_bytes(),
            )
            self.assertEqual(
                {path.name for path in output.iterdir()},
                {"manifest.json", "index.html", "browser.mjs", "runner.mjs", "widget.js",
                 "ALTCHA-LICENSE.txt", "ALTCHA-UPSTREAM", "ALTCHA-NOTICES", "tgext.altcha-LICENSE"},
            )
            self.assertEqual((output / "ALTCHA-LICENSE.txt").read_bytes(),
                             (ASSETS / "altcha/LICENSE.txt").read_bytes())
            self.assertEqual((output / "ALTCHA-UPSTREAM").read_bytes(),
                             (ASSETS / "altcha/UPSTREAM").read_bytes())
            for notice in (ASSETS / "altcha-notices").iterdir():
                self.assertEqual((output / "ALTCHA-NOTICES" / notice.name).read_bytes(),
                                 notice.read_bytes())
            with self.assertRaises(FileExistsError):
                self.generate(output)

    def test_invalid_workload_does_not_create_output(self):
        with TemporaryDirectory() as root:
            output = Path(root) / "benchmark"
            with self.assertRaises(ValueError):
                generate(output, algorithm="PBKDF2/SHA-256", costs=(10, 20),
                         work=(30,), samples=1, server_samples=1)
            self.assertFalse(output.exists())

    @unittest.skipUnless(shutil.which("node"), "Node.js >= 18 is optional")
    def test_benchmark_driver_and_shipped_worker(self):
        subprocess.run(["node", str(ROOT / "tests/test_benchmark_runner.mjs")],
                       check=True, capture_output=True, text=True, timeout=20)
        with TemporaryDirectory() as root:
            output = Path(root) / "benchmark"
            manifest = self.generate(output)
            result = subprocess.run(
                ["node", str(ROOT / "benchmarks/node_worker.mjs"), str(output / "manifest.json")],
                check=True, capture_output=True, text=True, timeout=20,
            )
            report = json.loads(result.stdout)
            self.assertEqual(report["kind"], "tgext.altcha-node-worker-results")
            self.assertEqual(report["workers"], 1)
            self.assertEqual(len(report["records"]), len(manifest["cases"]))
            self.assertTrue(all(record["status"] == "ok" for record in report["records"]))
