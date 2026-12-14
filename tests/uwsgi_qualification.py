"""Run replay-storage checks against real, isolated uWSGI worker profiles."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
import shlex
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from urllib.parse import urlencode

import altcha


ROOT = Path(__file__).resolve().parent.parent
CONTEXT = {"purpose": "uwsgi-qualification"}
PROFILES = {
    "prefork": ["--processes", "4"],
    "lazy": ["--processes", "4", "--lazy-apps"],
    "threads": ["--processes", "2", "--threads", "4"],
    "gevent": ["--processes", "2", "--gevent", "16", "--gevent-monkey-patch", "--lazy-apps"],
    "recycle": ["--processes", "4", "--max-requests", "40", "--min-worker-lifetime", "1"],
    "cheaper": ["--processes", "4", "--cheaper", "1", "--cheaper-initial", "1",
                "--cheaper-step", "1", "--cheaper-algo", "spare", "--cheaper-overload", "1"],
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def check_request_marker(response, expected):
    require(response.get("marker_before") == expected
            and response.get("marker_after") == expected,
            "TG2 request-local context changed across overlapping requests")
    return response


def count_server_tracebacks(log_path):
    # Registry cleanup can fail after HTTP headers and body were sent.
    # A successful HTTP response therefore cannot qualify the deployment
    # if the real server logged a Python traceback.
    with log_path.open(encoding="utf-8", errors="replace") as log:
        return sum("Traceback (most recent call last):" in line for line in log)


class Client:
    def __init__(self, port, token):
        self.port = port
        self.token = token

    def request(self, path, params=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=30)
        headers = {"X-Altcha-Test-Token": self.token}
        body = None
        if params is not None:
            body = urlencode(params)
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            conn.request("GET" if params is None else "POST", path, body, headers)
            response = conn.getresponse()
            data = response.read()
            require(response.status == 200, f"{path}: HTTP {response.status}")
            return json.loads(data)
        finally:
            conn.close()

    def proof(self):
        challenge = altcha.Challenge.from_dict(self.request(
            "/altcha/challenge?" + urlencode({"context": json.dumps(CONTEXT)})))
        solution = altcha.solve_challenge(challenge)
        require(solution is not None, "Unable to solve test challenge")
        return altcha.Payload(challenge, solution).to_base64()

    def submit(self, payload, delay=0.05):
        marker = secrets.token_hex(12)
        response = self.request("/submit", {"payload": payload, "delay": delay, "marker": marker})
        return check_request_marker(response, marker)

    def probe(self, delay=0):
        marker = secrets.token_hex(12)
        response = self.request("/probe?" + urlencode({"delay": delay, "marker": marker}))
        return check_request_marker(response, marker)


def burst(items, function):
    """Start independent HTTP connections at a barrier, with bounded workers."""
    gate = threading.Barrier(len(items), timeout=10)

    def task(item):
        gate.wait()
        return function(item)

    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        return list(pool.map(task, items))


def stats(port):
    with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
    return json.loads(b"".join(chunks))


def active_workers(port):
    return {str(w["id"]): w["pid"] for w in stats(port)["workers"]
            if w.get("pid", 0) > 0 and w.get("status") not in ("cheap", "cheaped")}


def wait_for(predicate, timeout, description, proc=None):
    until = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < until:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"uWSGI exited with status {proc.returncode}")
        try:
            value = predicate()
            if value:
                return value
        except (OSError, ValueError, RuntimeError) as exc:
            last_error = exc
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for {description}: {last_error}")


def observe(client, count=24, delay=0.2):
    return burst(list(range(count)), lambda _: client.probe(delay))


def check_identity(rows):
    require(all(type(r.get("worker")) is int and r["worker"] > 0
                and type(r.get("pid")) is int and r["pid"] > 0 for r in rows),
            "Response did not originate from a real uWSGI worker")


def overlap_in_worker(rows):
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a["pid"] == b["pid"] and max(a["start"], b["start"]) < min(a["end"], b["end"]):
                return True
    return False


def check_replay(client, report, delay):
    payload = client.proof()
    rows = burst([payload] * 24, lambda p: client.submit(p, delay))
    report["same_proof"] = rows
    check_identity(rows)
    winners = [r for r in rows if r["verified"] and r["reason"] == "valid"]
    require(len(winners) == 1, f"Expected one winner, got {len(winners)}")
    require(all(r == winners[0] or (not r["verified"] and r["reason"] == "already_used")
                for r in rows), "Unexpected result while consuming the same proof")
    require(sum(r["verified"] for r in rows) == 1, "More than one verified response")
    return payload, winners[0]


def check_distinct(client, report):
    proofs = [client.proof() for _ in range(12)]
    accepted = burst(proofs, client.submit)
    report["distinct_proofs"] = accepted
    check_identity(accepted)
    require(all(r["verified"] and r["reason"] == "valid" for r in accepted),
            "Concurrent independent proofs were not all accepted")
    rejected = burst(proofs, client.submit)
    report["distinct_replays"] = rejected
    check_identity(rejected)
    require(all(not r["verified"] and r["reason"] == "already_used" for r in rejected),
            "Independent proof evidence was lost")


def check_recycle(client, report, payload, winner, stats_port):
    # Deliberately hit the test-only max-requests limit. Observe a changed
    # PID in the winning worker's slot, then prove replay rejection there.
    for _ in range(30):
        observe(client, count=16, delay=0.02)
        current = active_workers(stats_port)
        replacement = current.get(str(winner["worker"]))
        if replacement and replacement != winner["pid"]:
            rows = burst([payload] * 24, client.submit)
            report["recycle_replays"] = rows
            check_identity(rows)
            require(all(not r["verified"] and r["reason"] == "already_used" for r in rows),
                    "Replay accepted or storage failed after worker recycle")
            if any(r["worker"] == winner["worker"] and r["pid"] != winner["pid"] for r in rows):
                report["recycled_worker"] = {"slot": winner["worker"], "old_pid": winner["pid"],
                                             "new_pids": sorted({r["pid"] for r in rows
                                                 if r["worker"] == winner["worker"]})}
                return
    raise RuntimeError("Did not observe replay on the recycled winning worker slot")


def check_profile(client, profile, report, stats_port):
    if profile == "cheaper":
        initial = wait_for(lambda: active_workers(stats_port), 15, "initial cheaper worker")
        report["cheaper_initial_workers"] = initial
        require(len(initial) == 1, "Expected one initial cheaper worker")
    else:
        probes = observe(client)
        report["initial_probes"] = probes
        check_identity(probes)
        require(len({r["pid"] for r in probes}) >= 2, "Did not observe multiple workers")
        if profile in ("threads", "gevent"):
            require(overlap_in_worker(probes), "No overlapping requests in one worker")
        if profile == "gevent":
            require(all(r["gevent_patched"] for r in probes), "Gevent monkey patch not active")

    if profile == "cheaper":
        # Distinct PIDs alone could also mean sequential replacement. Sample
        # the live uWSGI stats while requests are outstanding to prove actual
        # scale-up, then observe scale-down separately.
        observed = [initial]
        report["cheaper_worker_snapshots"] = observed
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(check_replay, client, report, 0.45)
            while not future.done():
                workers = active_workers(stats_port)
                if workers != observed[-1]:
                    observed.append(workers)
                time.sleep(0.15)
            payload, winner = future.result()
        report["cheaper_peak_workers_observed"] = max(map(len, observed))
        require(report["cheaper_peak_workers_observed"] > 1, "Cheaper did not scale up")
    else:
        payload, winner = check_replay(client, report, delay=0.1)
    require(len({r["pid"] for r in report["same_proof"]}) >= 2,
            "Replay contention did not reach multiple workers")
    check_distinct(client, report)

    if profile == "recycle":
        check_recycle(client, report, payload, winner, stats_port)
    if profile == "cheaper":
        # The contention batch must have reached different workers and
        # worker count must return to its configured minimum when idle.
        shrunk = wait_for(lambda: (workers if len(workers := active_workers(stats_port)) == 1 else None),
                          45, "cheaper shrink to one worker")
        report["cheaper_shrunk_workers"] = shrunk

    result = client.submit(payload)
    report["final_replay"] = result
    check_identity([result])
    require(not result["verified"] and result["reason"] == "already_used",
            "Replay evidence was lost before the final request")


@contextmanager
def launch(command, env, log_path):
    with log_path.open("wb") as log:
        proc = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log,
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            yield proc
        finally:
            # Terminate only the newly launched disposable test process
            # group, never a running service or Emperor.
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new report/log directory")
    parser.add_argument("--uwsgi", default="uwsgi", help="uWSGI executable")
    parser.add_argument("--plugin", action="append", default=[], help="repeat for modular builds")
    parser.add_argument("--virtualenv", type=Path, help="optional Python environment for uWSGI")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"profile": args.profile, "python": sys.version, "status": "failed"}
    log_path = args.output / "uwsgi.log"
    try:
        with TemporaryDirectory(prefix="altcha-uwsgi-") as directory:
            token = secrets.token_hex(32)
            env = {**{key: value for key, value in os.environ.items()
                      if not key.startswith("UWSGI_")}, "ALTCHA_QUALIFICATION_DIR": directory,
                   "ALTCHA_QUALIFICATION_PROFILE": args.profile,
                   "ALTCHA_QUALIFICATION_SECRET": secrets.token_hex(32),
                   "ALTCHA_QUALIFICATION_TOKEN": token,
                   "PYTHONPATH": os.pathsep.join((str(ROOT), str(ROOT / "tests"),
                                                os.environ.get("PYTHONPATH", "")))}
            port = available_port()
            stats_port = available_port()
            while stats_port == port:
                stats_port = available_port()
            command = [args.uwsgi]
            for plugin in args.plugin:
                command.extend(["--plugin", plugin])
            if args.virtualenv:
                command.extend(["--virtualenv", str(args.virtualenv.resolve())])
            command.extend(["--master", "--die-on-term", "--need-app", "--enable-threads",
                            "--http-socket", f"127.0.0.1:{port}", "--stats", f"127.0.0.1:{stats_port}",
                            "--module", "uwsgi_fixture.wsgi:application"])
            command.extend(PROFILES[args.profile])
            report["command"] = shlex.join(command)
            client = Client(port, token)
            with launch(command, env, log_path) as proc:
                initial = wait_for(lambda: client.request("/"), 30, "test application", proc)
                check_identity([initial])
                report["startup"] = initial
                check_profile(client, args.profile, report, stats_port)
            report["server_tracebacks"] = count_server_tracebacks(log_path)
            require(report["server_tracebacks"] == 0,
                    f"uWSGI logged {report['server_tracebacks']} Python traceback(s)")
            report["status"] = "passed"
    except Exception as exc:
        report["error"] = str(exc)
        print(f"Qualification failed: {exc}", file=sys.stderr)
    finally:
        if log_path.is_file():
            report["server_tracebacks"] = count_server_tracebacks(log_path)
        (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"uWSGI {args.profile}: {report['status']}; reports in {args.output}")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
