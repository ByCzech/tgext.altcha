"""Fixture and result-checking regressions; no simulated uWSGI scheduler."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from webob import Request

from uwsgi_qualification import check_identity, overlap_in_worker, burst
from uwsgi_fixture.app import make_app
from tg_integration_scenarios import solve, with_context


ROOT = Path(__file__).resolve().parent.parent


class QualificationTests(unittest.TestCase):
    def test_fixture_token_and_replay(self):
        # Run in a separate process as TG2 and tgext.pluggable hooks are
        # process-wide. Exercise the real consumer using WebOb.
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve())],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": os.pathsep.join((str(ROOT), str(ROOT / "tests")))},
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_overlap_requires_same_pid(self):
        one = {"pid": 1, "start": 1.0, "end": 3.0}
        two = {"pid": 1, "start": 2.0, "end": 4.0}
        self.assertTrue(overlap_in_worker([one, two]))
        self.assertFalse(overlap_in_worker([one, {**two, "pid": 2}]))
        self.assertFalse(overlap_in_worker([one, {**two, "start": 3.0}]))

    def test_identity_requires_real_worker(self):
        check_identity([{"pid": 1, "worker": 1}])
        for value in (None, 0, True):
            with self.assertRaises(RuntimeError):
                check_identity([{"pid": 1, "worker": value}])

    def test_burst_collects_all_results(self):
        self.assertEqual(burst(list(range(12)), lambda x: x * 2),
                         list(range(0, 24, 2)))


def fixture_scenario():
    with TemporaryDirectory() as root:
        app = make_app(Path(root), "test-secret", "private-token")
        headers = {"X-Altcha-Test-Token": "private-token"}

        def request(path, post=None, authorized=True):
            req = Request.blank(path, headers=headers if authorized else {},
                                **({"POST": post} if post is not None else {}))
            response = req.get_response(app)
            _ = response.body
            return response

        assert request("/", authorized=False).status_int == 403
        response = request(with_context("/altcha/challenge", {"purpose": "uwsgi-qualification"}))
        assert response.status_int == 200, response.text
        payload = solve(response.json)
        assert request("/submit", post={"payload": payload}).json["verified"]
        response = request("/submit", post={"payload": payload})
        assert response.json["reason"] == "already_used"
        assert not response.json["verified"]
        response = request("/probe?delay=0.01").json
        assert response["end"] >= response["start"] and response["pid"] == os.getpid()


if __name__ == "__main__":
    fixture_scenario()
