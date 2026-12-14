"""Generate a static, test-only ALTCHA widget benchmark for a trusted web origin."""

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import platform
import secrets
import shutil
import ssl
import statistics
import time

import altcha
from tgext.altcha.configuration import PBKDF2_ALGORITHMS, PowSettings
from tgext.altcha.pow import PowAdapter


HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "tgext/altcha/public/js"
DEFAULT_COSTS = (1000, 5000, 20000)
DEFAULT_WORK = (200000, 1000000, 4000000)
BENCHMARK_TTL = 86400  # Static, disposable test vectors; not production policy.


def positive_list(value):
    try:
        values = tuple(int(item) for item in value.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected comma-separated integers") from None
    if not values or any(n <= 0 for n in values) or len(set(values)) != len(values):
        raise argparse.ArgumentTypeError("expected distinct positive integers")
    return values


def duration_ms(operation):
    start = time.perf_counter_ns()
    result = operation()
    return result, (time.perf_counter_ns() - start) / 1e6


def make_adapter(secret, algorithm, cost, counter):
    return PowAdapter(PowSettings(
        hmac_secret=secret, algorithm=algorithm, cost=cost,
        counter_min=counter, counter_max=counter, challenge_ttl=BENCHMARK_TTL,
    ))


def server_timings(adapter, counter, repetitions):
    """Time production adapter issuance and verification, not client search."""
    issue, verify = [], []
    for i in range(repetitions + 1):
        challenge, elapsed = duration_ms(adapter.create_challenge)
        parsed = altcha.Challenge.from_dict(challenge)
        # The generator knows the chosen counter; derive only that key using
        # the upstream implementation. This is setup, outside both timings.
        solution = altcha.solve_challenge(parsed, counter_start=counter)
        if solution is None or solution.counter != counter:
            raise RuntimeError("Failed to construct benchmark proof")
        payload = altcha.Payload(parsed, solution).to_base64()
        result, verification_ms = duration_ms(lambda: adapter.verify_solution(payload))
        if not result.verified:
            raise RuntimeError(f"Benchmark proof rejected: {result.reason}")
        if i:  # Exclude one warm-up per cost.
            issue.append(elapsed)
            verify.append(verification_ms)
    return {"issue_ms": issue, "verify_ms": verify}


def generate(output, *, algorithm, costs, work, samples, server_samples):
    if not 1 <= samples <= 10 or not 1 <= server_samples <= 200:
        raise ValueError("samples must be 1..10 and server samples 1..200")
    if not costs or not work or len(costs) * len(work) * samples > 100:
        raise ValueError("benchmark must contain 1..100 measured cases")
    if any(not 1 <= cost <= 100000 for cost in costs):
        raise ValueError("benchmark costs must be 1..100000")
    if any(not max(costs) * 2 <= amount <= 10000000 for amount in work):
        raise ValueError("work must be at least twice the largest cost and at most 10000000")
    if len(set(costs)) != len(costs) or len(set(work)) != len(work):
        raise ValueError("costs and work targets must be distinct")

    # Refuse to overwrite any existing directory. Only public benchmark files
    # are written, not the ephemeral key or application configuration.
    output.mkdir(parents=True, exist_ok=False)
    secret = secrets.token_hex(32)
    warmup = make_adapter(secret, algorithm, 100, 19)
    cases = []
    for amount in work:
        # Group cases by work target, interleaving costs across repeat rounds.
        for sample in range(1, samples + 1):
            for cost in costs:
                counter = amount // cost - 1
                adapter = make_adapter(secret, algorithm, cost, counter)
                cases.append({
                    "id": f"c{cost}-w{amount}-s{sample}",
                    "cost": cost, "work_target": amount,
                    "counter": counter, "sample": sample,
                    "challenge": adapter.create_challenge(),
                })
    server = []
    for cost in costs:
        timings = server_timings(make_adapter(secret, algorithm, cost, 1), 1, server_samples)
        server.append({"cost": cost, **timings})
        print(f"cost={cost}: issuance median={statistics.median(timings['issue_ms']):.3f} ms; "
              f"verification median={statistics.median(timings['verify_ms']):.3f} ms")

    manifest = {
        "schema": 1,
        "kind": "tgext.altcha-pow-benchmark",
        "generated_at": int(time.time()),
        "algorithm": algorithm,
        "widget": "3.9.0",
        "server": {
            "platform": platform.platform(), "python": platform.python_version(),
            "openssl": ssl.OPENSSL_VERSION, "altcha": version("altcha"),
            "measurements": server,
        },
        "warmup": {
            "id": "warmup", "cost": 100, "counter": 19,
            "challenge": warmup.create_challenge(),
        },
        "cases": cases,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for name in ("index.html", "browser.mjs", "runner.mjs"):
        shutil.copyfile(HERE / name, output / name)
    shutil.copyfile(ASSETS / "altcha/main/altcha.i18n.min.js", output / "widget.js")
    shutil.copyfile(ASSETS / "altcha/LICENSE.txt", output / "ALTCHA-LICENSE.txt")
    shutil.copyfile(ASSETS / "altcha/UPSTREAM", output / "ALTCHA-UPSTREAM")
    shutil.copytree(ASSETS / "altcha-notices", output / "ALTCHA-NOTICES")
    shutil.copyfile(HERE.parent / "LICENSE", output / "tgext.altcha-LICENSE")
    print(f"Wrote {len(cases)} measured cases to {output}")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new output directory (must not exist)")
    parser.add_argument("--algorithm", choices=PBKDF2_ALGORITHMS, default=PBKDF2_ALGORITHMS[0])
    parser.add_argument("--costs", type=positive_list, default=DEFAULT_COSTS)
    parser.add_argument("--work", type=positive_list, default=DEFAULT_WORK,
                        help="comma-separated targets for cost * (counter + 1)")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--server-samples", type=int, default=20)
    args = parser.parse_args()
    try:
        generate(args.output, algorithm=args.algorithm, costs=args.costs, work=args.work,
                 samples=args.samples, server_samples=args.server_samples)
    except (ValueError, FileExistsError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
