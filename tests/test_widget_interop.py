"""Optional Node-based protocol test using the shipped upstream worker."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

from tgext.altcha.configuration import PBKDF2_ALGORITHMS
from test_pow import make_adapter


@unittest.skipUnless(shutil.which("node"), "Node.js >= 18 is needed for the worker test")
class WidgetInteropTests(unittest.TestCase):
    def test_vendored_pbkdf2_worker_and_browser_payload_encoding(self):
        tests = Path(__file__).resolve().parent
        worker = tests.parent / "tgext/altcha/public/js/altcha/workers/pbkdf2.js"
        context = {
            "purpose": "registration", "tenant": 17, "active": True,
            "fraction": 0.125, "optional": None, "quote": 'a "quotation"',
        }
        adapters = [make_adapter(algorithm) for algorithm in PBKDF2_ALGORITHMS]
        challenges = [adapter.create_challenge(context) for adapter in adapters]
        process = subprocess.run(
            ["node", str(tests / "solve_widget_challenges.mjs"), str(worker)],
            input=json.dumps(challenges), text=True,
            capture_output=True, check=True, timeout=20,
        )
        payloads = json.loads(process.stdout)
        self.assertEqual(len(payloads), len(adapters))
        for algorithm, adapter, payload in zip(PBKDF2_ALGORITHMS, adapters, payloads):
            with self.subTest(algorithm=algorithm):
                result = adapter.verify_solution(payload)
                self.assertTrue(result.verified, result.reason)
                self.assertEqual(result.context, context)


if __name__ == "__main__":
    unittest.main()
