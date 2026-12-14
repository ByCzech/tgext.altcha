# PBKDF2 difficulty and browser qualification

## What is being measured

In deterministic PoW v2, the issuer selects a counter uniformly from the
configured inclusive interval and derives the key once. The client searches
from zero (worker lanes stride through this search), and the current
full verifier derives the key once again. The server does not need to
search the counter interval. `counter_min` is the lower bound for the
issuer's selection, not the client's starting counter.

The nominal sequential count of PBKDF2 iterations is
`cost * (counter + 1)`. With multiple workers, this is a reference workload,
not the exact aggregate CPU work or a wall-clock prediction: workers can
perform extra attempts before the winning lane stops them. Initialization,
Web Crypto key import/deriveBits overhead, scheduling, thermal throttling and
other load matter. Cost also affects the issuer and verifier; increasing it
can make every legitimate challenge and valid verification more expensive
for the application. A larger counter range principally increases client
search work. Neither parameter proves the user is human.

The benchmark compares equal nominal workloads with different cost/counter
pairs. The default matrix is:

| PBKDF2 cost | Counter for 200,000 | Counter for 1,000,000 | Counter for 4,000,000 |
|---:|---:|---:|---:|
| 1,000 | 199 | 999 | 3999 |
| 5,000 | 39 | 199 | 799 |
| 20,000 | 9 | 49 | 199 |

Three fresh challenges per pair (27 cases); a separate warm-up is recorded,
not included in the sample counts. For custom work targets, the generator
uses integer division and reports both requested and actual nominal work.

## Generate the benchmark

From the source tree, with the usual core package dependencies installed:

```sh
PYTHONPATH=. python3 benchmarks/generate.py /tmp/altcha-benchmark
```

The output directory must not already exist. Use a fresh directory if
regenerating. It contains only static HTML, JavaScript, test challenge JSON
and a byte-for-byte copy of the vendored multilingual widget together with
its original license and provenance and the benchmark code license. All challenges
are made by the normal PoW adapter, with a random disposable HMAC secret that
is never written out. They are **not** valid production challenges. The
counter is deliberately disclosed for testing, and the challenges are
usable for one day; regenerate if expired.

The generator also measures issuance and full cryptographic verification
through the production adapter (20 samples per cost by default, excluding a
warm-up). The known counter is used to prepare a proof outside these timing
windows, via the upstream Python library. These timings include the adapter
and signature checks but exclude TG2 dispatch, network and replay storage;
measure those separately in real deployments. All raw server timings and
the generator's Python/OS/OpenSSL/library metadata are in the manifest.
Generate on a representative deployment server to measure its costs, or
repeat generation there for server-specific results.

Optional controls:

```sh
PYTHONPATH=. python3 benchmarks/generate.py /tmp/altcha-benchmark-sha512 \
  --algorithm PBKDF2/SHA-512 --costs 1000,5000,20000 \
  --work 200000,1000000,4000000 --samples 5 --server-samples 30
```

These controls affect disposable test vectors only, never deployment
settings. Defaults remain SHA-256 for the project.

## Run on a desktop or notebook

Serve only the generated directory over loopback, for example:

```sh
python3 -m http.server --bind 127.0.0.1 --directory /tmp/altcha-benchmark 8765
```

Open **http://localhost:8765/**. Use an up-to-date browser, leave the tab
visible and the device awake. Enter a device label (CPU/model, if known).
Use the upstream default worker count first. Press Start, then Download
JSON after completion. For a second run, select 1 or 4 workers; the page
does not change the production widget configuration. Save partial results
if the device is too slow or gets hot; computation is stopped on user
request or when the page is hidden. No results are uploaded automatically.

## Run on a phone/tablet

Copy the generated directory to a temporary **HTTPS** virtual host or
directory served by an existing web server with a certificate trusted by
the client. The benchmark is entirely static; it does not require TG2,
an exposed Python test server, a production session or a production secret
on that server. Make sure `.mjs` and `.js` files have a JavaScript MIME type
(e.g. `text/javascript` or `application/javascript`). The HTML uses relative
URLs, so a subdirectory works when opened with its trailing slash.

Ordinary HTTP on an intranet IP or host is not a secure context. The
localhost exception refers to the device running the browser, not the
server on another machine. Do not disable browser security checks to run
this test. If the host has a restrictive CSP, adapt a separate test location
rather than weakening a production policy. See the CSP section below.

Run on at least a typical desktop and a slower mobile device; a newer
phone, older notebook or tablet is also useful. State if battery saver or
thermal throttling is active. Download the JSON results for each browser and
worker setting to compare separately.

## Interpret the result

The page calls the actual shipped widget's public `verify()` method.
It measures elapsed wall-clock time including worker startup but excluding
network challenge fetch (the signed challenge is already available locally).
It also records the winning worker's reported time, nominal iterations,
worker mode/count, browser metadata, failures and partial runs. The
benchmark sets `minDuration: 0` to reveal short work durations; the unchanged
production widget's own minimum is 500 ms unless explicitly configured.
The browser checks that the returned payload corresponds to the expected
test challenge and counter. It does not provide server-side HMAC/replay
verification: the separate real-form smoke test exercises that path.

Compare medians and worst observed times by **algorithm, workload, device,
browser and worker mode**. Do not mix worker settings or failed/aborted
records; `oom_retry` is separately marked and the actual fallback count is
not inferred from the configured count. The winning worker time is not
total CPU time. Three samples per point are a screening measurement, not
a reliable high percentile estimate. After selecting candidates, measure
the expected counter interval and investigate slow-device tails with more
samples and actual form submissions. The initial profile has been approved based on the measurements below.
Continue qualifying slow-device tails and the deployment server before
raising difficulty or relying on any particular latency.

For a local preliminary single-lane comparison, without a browser:

```sh
node benchmarks/node_worker.mjs /tmp/altcha-benchmark/manifest.json > node-results.json
```

This runs the exact vendored PBKDF2 worker code with Node.js Web Crypto
(Node >= 18), not a separate solver. It does not create browser workers,
measure startup or parallel scheduling, or replace browser/mobile
measurements.

## Initial difficulty and measured results

The initial server profile is PBKDF2/SHA-256, cost 1000 and inclusive
counter range 1000..4000. These are configurable defaults (about one to
four million nominal PBKDF2 iterations); the client still starts at zero.

The maintainer measured 162 cases each on Speedy (Ryzen 7 5700G,
Chromium 158) and Infinix Note 30 5G (Dimensity 6080, Chromium 156).
All 324 cases completed successfully, with three repetitions per cell
and worker modes default, 1, 2, 4, 8 and 16. At four workers, median
wall-clock milliseconds for cost 1000 were:

| Device | 200,000 iterations | 1,000,000 iterations | 4,000,000 iterations |
|---|---:|---:|---:|
| Speedy | 35.4 | 135.2 | 507.8 |
| Infinix Note 30 5G | 96.2 | 298.7 | 1091.4 |

At four million nominal iterations and four workers, costs 5000 and
20000 yielded 501.7/501.7 ms on Speedy and 1028.7/1020.5 ms on Infinix.
On Speedy the median adapter issuance/verification times for cost
1000/5000/20000 were 0.217/0.240, 0.893/0.920 and 3.447/3.454 ms,
respectively. These timings exclude HTTP and replay storage.
The lower cost offers comparable client latency with considerably lower
server derivation cost. Four workers is a recommendation, not an override:
when desired, set `workers="4"` on HTML widgets or `workers=4` on TW2
AltchaField. Neither the upstream default nor automatic mode is changed.
These results are screening measurements, not high-percentile guarantees
or evidence of resistance to optimized native/GPU solvers.

## Real form and CSP qualification

The separate loopback-only test in `tests/browser_smoke.py` uses real TG2/TW2
forms and actual challenge fetch/verification. Run it with the optional
TW2 extra, Kajiki, Playwright and a supported test browser, e.g.:

```sh
ALTCHA_CHROMIUM_EXECUTABLE=/usr/bin/chromium \
  PYTHONPATH=. python3 tests/browser_smoke.py

ALTCHA_CHROMIUM_EXECUTABLE=/usr/bin/chromium \
  PYTHONPATH=. python3 tests/browser_smoke.py --csp
```

For Playwright-managed browser installations use `--engine firefox` or
`--engine webkit` (or Chromium without specifying an executable). The
script requires a compatible browser binary; an arbitrary system Firefox
may not support Playwright's protocol.

The `--csp` test uses a fresh style nonce per response and listens for
`securitypolicyviolation` events. By inspection of the 3.9.0 main bundle,
the widget inserts a style element and obtains its nonce from
`meta[name=csp-nonce]` when available (or the current script's nonce).
Its embedded workers use blob URLs. An example **candidate policy under
test**, not an already qualified deployment policy:

```
default-src 'none'; script-src 'self';
style-src 'self' 'nonce-<per-response-nonce>'; worker-src blob:;
connect-src 'self'; img-src 'self' data:; font-src 'self';
base-uri 'none'; form-action 'self'; frame-ancestors 'none'
```

The page's meta element must carry the same fresh nonce as its response
policy. Do not use a fixed nonce in production. The integration does not
set CSP headers or add unsafe-inline/unsafe-eval. Some application-specific
styles or browser behavior may require other measures; the vendored
external build and separate workers/CSS are possible follow-up options if
blob workers cannot be permitted. Verify the actual host policy, HTTPS,
and consumer forms before production use. The CSP WSGI tests check header
and nonce consistency only. The maintainer reported successful Chromium
Playwright fixture runs both with CSP disabled and with this candidate
policy enforced, without recorded violations. This is localhost fixture
qualification; actual site policies and HTTPS remain to be verified.
