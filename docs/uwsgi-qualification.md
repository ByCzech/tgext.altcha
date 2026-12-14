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
12 subsequent replays. One final replay must still be rejected.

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
3.12.16 and Gevent 26.9.0; all six profiles passed. Repeat on the
maintainer's real Debian/Python/uWSGI versions and filesystems before
declaring deployment qualification complete.
