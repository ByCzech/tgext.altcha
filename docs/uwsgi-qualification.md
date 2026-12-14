# uWSGI replay storage qualification

The optional test driver launches a disposable local uWSGI process group,
serving an actual TG2 application and standard pluggable challenge endpoint.
The consumer verifies via the package-level API. It uses a random test
secret, low test-only PoW settings, a private temporary Beaker directory
and an independent request token. Neither these endpoints nor the fixture
are included in the runtime wheel. The test does not modify existing
applications, deployment configuration or an Emperor instance.

Run from the source tree as an unprivileged user, with the normal core
dependencies installed. The driver needs the Python ALTCHA library and
the real uWSGI executable with a matching Python plugin. TW2 is not
needed. For modular Debian builds use the relevant installed plugins
(e.g. `python3`, and `gevent_python3` for Gevent). See Debian package
file lists for [Python](https://packages.debian.org/trixie/amd64/uwsgi-plugin-python3/filelist)
and [Gevent](https://packages.debian.org/trixie/amd64/uwsgi-plugin-gevent-python3/filelist).
For a self-contained uWSGI binary omit `--plugin`; if it embeds a
compatible Python and requires a virtual environment, use
`--virtualenv /path/to/environment`.

The fixture uses the checkout via PYTHONPATH. In environments with a
legacy shared `tgext/__init__.py`, the test fixture extends the namespace
using Python's standard `pkgutil.extend_path`; no runtime package is
modified. The regular production package still uses PEP 420.

## Execute

Each run requires a new output directory. Start with prefork:

```sh
PYTHONPATH=. python3 tests/uwsgi_qualification.py \
  --uwsgi /usr/bin/uwsgi --plugin python3 \
  --profile prefork --output /tmp/altcha-uwsgi-prefork
```

All synchronous profiles on a Debian modular installation:

```sh
out=$(mktemp -d /tmp/altcha-qualification-results.XXXXXX)
for profile in prefork lazy threads recycle cheaper; do
    PYTHONPATH=. python3 tests/uwsgi_qualification.py \
        --uwsgi /usr/bin/uwsgi --plugin python3 \
        --profile "$profile" --output "$out/$profile" || break
done
```

Gevent separately (requires a matching Gevent plugin and Python library):

```sh
PYTHONPATH=. python3 tests/uwsgi_qualification.py \
    --uwsgi /usr/bin/uwsgi --plugin python3 --plugin gevent_python3 \
    --profile gevent --output "$out/gevent"
```

For Gevent the test WSGI entrypoint calls the standard
`gevent.monkey.patch_all()` before importing TG2, in addition to the
uWSGI Gevent configuration. Do the equivalent at the start of an actual
Gevent application's WSGI bootstrap, before TG2 or other libraries create
thread-local instances. Do not add unconditional monkey patching to
tgext.altcha.

The driver only binds randomly selected HTTP/stats ports on 127.0.0.1,
removes its temporary replay directory on completion, and stops only
the child process group it started. If a port is unavailable, retry with
a fresh output directory. This is a local fixture; do not expose it or
the stats endpoint via a reverse proxy. Inherited UWSGI_* environment
settings are deliberately excluded from the spawned server.

## Expected evidence

All profiles require exactly one accepted response for 24 simultaneous
submissions of the same signed proof, with all other replies
`already_used` and actual responses from multiple worker PIDs. They also
issue and concurrently consume 12 independent proofs and reject all
12 subsequent replays. One final replay must still be rejected. Both
probe and submit requests carry unique test markers, checked through
TG2's actual request-local proxy before and after a deliberate yield.
The complete server log must contain no Python tracebacks, including
tracebacks from WSGI iterable cleanup after a successful HTTP response.

| Profile | Additional required observation |
|---|---|
| prefork | Four configured workers, preloaded app and multiple observed PIDs |
| lazy | Four configured workers, independently loaded apps and shared evidence |
| threads | Overlapping requests within the same worker PID |
| gevent | Overlapping requests within the same worker PID; active time/threading monkey patching |
| recycle | Changed PID in the originally accepting worker slot and replay rejection by its replacement |
| cheaper | Actual scale-up recorded by uWSGI stats, then scale-down to one worker with replay still rejected |

The recycle profile uses a short test-only max-requests/min-worker-lifetime
setting. Cheaper uses the standard spare algorithm with one initial and up
to four workers; it samples stats under deliberate concurrent load and waits
for an observed return to one worker. The busyness algorithm, site-specific
settings, Emperor behavior, NGINX deployment and application integrations
are separate real deployment qualification tasks.

Each output directory contains `report.json` and `uwsgi.log`, including
worker identities, validation reasons, lifecycle observations and errors.
The driver does not write HMAC secrets, request tokens or proof payloads
into the JSON report. The subprocess log is retained for diagnosis
(review it before sharing if your installed uWSGI prints environment
details). The exit code is nonzero when a required observation or
validation fails; a missing dependency or an unobserved lifecycle event is
not counted as a success.

Bundle the output directories for review, e.g.:

```sh
tar -cJf /tmp/altcha-uwsgi-results.tar.xz -C "$out" .
```

The automated unittest coverage checks the actual WSGI fixture, result
checks and concurrency driver helpers without requiring uWSGI; it is not
a substitute for the live six-profile test.

Initial local qualification used uWSGI 2.0.31 compiled against Python
3.12.16 and Gevent 26.9.0; all six profiles passed.

The maintainer subsequently ran all six profiles on a separate Debian 13
development machine using uWSGI 2.0.28-debian, Python 3.13.5 and Gevent
24.11.1. All six originally reported PASS for HTTP/replay checks:
exactly one of 24 competing submissions succeeded, all 12 independent
proofs were accepted, all 12 replays were rejected, and the final replay
remained rejected. The recycle profile rejected 24 replays across four
replacement worker PIDs (including the original accepting slot).
Cheaper stats observed one, three, then one worker. The five non-Gevent
server logs contained no Python tracebacks.

However, the Gevent log contained 68 TG2 registry cleanup AssertionErrors
despite HTTP 200 replies. This invalidates that profile's original PASS.
TG2 2.5.0 constructs its stacked request-local proxies during import,
using the then-current threading.local. On uWSGI 2.0.28 the plugin's
monkey patch can occur after the WSGI application is loaded; the preexisting
thread-local objects are not retroactively converted into greenlet locals.
The same failure was reproduced with a late patch on Python 3.13.5 and
Gevent 24.11.1, and with a real locally compiled uWSGI 2.0.28 on Python
3.12.16 (66 tracebacks with the old fixture). Explicit early patching
before importing TG2 resolved it locally: request marker checks, replay
checks, overlapping requests and zero server tracebacks all passed.
With only the strengthened checks but without early patching, the real
uWSGI test failed on request-local context changes. With both fixes, all
six local uWSGI 2.0.28 profiles passed with zero server tracebacks.

The updated driver checks request-local identity and the final server
log so a post-response cleanup error cannot be mistaken for a success.
The maintainer repeated the corrected Gevent profile on uWSGI
2.0.28-debian, Python 3.13.5 and Gevent 24.11.1. Both worker PIDs
confirmed active monkey patching; request-local marker and overlap checks
passed. One of 24 competing submissions was accepted, all 12 independent
proofs passed, their replays and the final replay were rejected, and the
complete server log contained zero Python tracebacks. The six Debian
fixture profiles are now qualified.

Qualify actual consumer applications, their storage filesystem and
site-specific uWSGI/NGINX settings, including busyness/Emperor as
applicable.
