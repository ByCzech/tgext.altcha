"""Fixture and result-checking regressions; no simulated uWSGI scheduler."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from webob import Request

from uwsgi_qualification import (burst, check_identity, check_request_marker,
                                  count_server_tracebacks, overlap_in_worker)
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


    def test_request_marker_requires_both_observations(self):
        check_request_marker({"marker_before": "a", "marker_after": "a"}, "a")
        for response in ({"marker_before": "a", "marker_after": "b"},
                         {"marker_before": "b", "marker_after": "a"}, {}):
            with self.subTest(response=response):
                with self.assertRaises(RuntimeError):
                    check_request_marker(response, "a")

    def test_server_log_detects_failures_after_http_success(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "uwsgi.log"
            path.write_text("GET /probe => HTTP/1.1 200\n", encoding="utf-8")
            self.assertEqual(count_server_tracebacks(path), 0)
            with path.open("a", encoding="utf-8") as log:
                log.write("Traceback (most recent call last):\nAssertionError: registry cleanup\n")
                log.write("GET /probe => HTTP/1.1 200\n")
                log.write("Traceback (most recent call last):\nAssertionError: registry cleanup\n")
            self.assertEqual(count_server_tracebacks(path), 2)

    @unittest.skipUnless(importlib.util.find_spec("gevent"), "Gevent is optional")
    def test_gevent_entrypoint_preserves_request_locals(self):
        # Import exactly the same entrypoint as uWSGI in a new interpreter;
        # no TG2 imports before its explicit gevent bootstrap.
        scenario = """
from uwsgi_fixture.wsgi import application
import gevent
from webob import Request

def probe(marker):
    req = Request.blank("/probe?delay=0.05&marker=" + marker,
                        headers={"X-Altcha-Test-Token": "fixture-token"})
    response = req.get_response(application)
    data = response.json
    assert response.status_int == 200, response.status
    assert data["gevent_patched"]
    assert data["marker_before"] == marker == data["marker_after"], data
    return data

jobs = [gevent.spawn(probe, str(i)) for i in range(12)]
gevent.joinall(jobs, raise_error=True)
rows = [job.value for job in jobs]
assert max(row["start"] for row in rows) < min(row["end"] for row in rows)
"""
        with TemporaryDirectory() as directory:
            env = {**os.environ,
                   "ALTCHA_QUALIFICATION_PROFILE": "gevent",
                   "ALTCHA_QUALIFICATION_DIR": directory,
                   "ALTCHA_QUALIFICATION_SECRET": "test-secret",
                   "ALTCHA_QUALIFICATION_TOKEN": "fixture-token",
                   "PYTHONPATH": os.pathsep.join((str(ROOT), str(ROOT / "tests")))}
            result = subprocess.run([sys.executable, "-c", scenario], cwd=ROOT, env=env,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("Traceback (most recent call last):", result.stderr)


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
        accepted = request("/submit", post={"payload": payload, "marker": "first"}).json
        check_request_marker(accepted, "first")
        assert accepted["verified"]
        response = request("/submit", post={"payload": payload, "marker": "second"})
        assert response.json["reason"] == "already_used"
        assert not response.json["verified"]
        check_request_marker(response.json, "second")
        response = request("/probe?delay=0.01&marker=probe").json
        check_request_marker(response, "probe")
        assert response["end"] >= response["start"] and response["pid"] == os.getpid()


if __name__ == "__main__":
    fixture_scenario()
