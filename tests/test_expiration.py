from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node.js is needed for the event handler test")
class ExpirationHandlerTests(unittest.TestCase):
    def test_reset_only_expired_opt_in_widgets_without_solving(self):
        tests = Path(__file__).resolve().parent
        handler = tests.parent / "tgext/altcha/public/js/altcha-expiration.js"
        subprocess.run(
            ["node", str(tests / "test_expiration_handler.mjs"), str(handler)],
            check=True, capture_output=True, text=True, timeout=20,
        )


if __name__ == "__main__":
    unittest.main()
