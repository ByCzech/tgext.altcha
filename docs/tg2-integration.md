# TurboGears2 integration

## Activate the pluggable

Use the host application's normal configuration, both with the modern TG2
application configurator and with the compatibility AppConfig in TG2 2.5:

```python
from tgext.pluggable import plug

plug(base_config, "tgext.altcha")
```

An alternate mount can be supplied through the usual `appid` argument,
including a nested mount on an existing controller. The default is
`altcha`. Use `tgext.pluggable.plugged()` to check activation if the consumer
supports optional ALTCHA; do not equate package installation with activation.

The service is created during application setup and is stored in that
application's TG2 configuration. Invalid settings or unavailable replay
storage prevent successful startup. There is no global switch that silently
disables protection.

## Deployment configuration

Set the following values in the application configuration (for example,
the deployment INI's application section):

| Option | Requirement or default |
|--------|------------------------|
| `altcha.hmac_secret` | Required, high-entropy private secret |
| `altcha.algorithm` | `PBKDF2/SHA-256` (also SHA-384 and SHA-512 variants) |
| `altcha.cost` | Required positive integer |
| `altcha.counter_min` | Required positive inclusive minimum |
| `altcha.counter_max` | Required inclusive maximum |
| `altcha.challenge_ttl` | 180 seconds |
| `altcha.storage_dir` | Required private application directory |
| `altcha.storage_cleanup_interval` | 60 seconds |

Generate a private secret, for example with
`python3 -c 'import secrets; print(secrets.token_hex(32))'`.
Keep it stable and shared among the workers of a single application, and
use independent secrets for independent security domains. Do not put the
secret in client-side data or public configuration files.

Use low cost/counter settings only for smoke tests. Production difficulty
defaults must be established by measurement on representative clients.
See [replay storage](replay-storage.md) for directory permissions, tmpfs,
failure semantics and worker/storage lifetime.

## Challenge endpoint and local widget resources

The default endpoint is GET `/altcha/challenge`. A new challenge is issued
on demand with no-store response headers. Non-GET requests are rejected.
There is deliberately no public HTTP verification endpoint.

Generate URLs with the standard TG2 and pluggable URL helpers so a custom
mount, WSGI SCRIPT_NAME or reverse-proxy URL prefix is respected:

```python
import json
from tg import url
from tgext.pluggable import plug_url

context = {"purpose": "contact"}
challenge_url = plug_url(
    "tgext.altcha", "/challenge",
    params={"context": json.dumps(context, separators=(",", ":"))},
)
widget_js_url = url("/_pluggable/tgext.altcha/js/altcha/main/altcha.min.js")
```

Use the generated challenge URL as the upstream widget's challenge URL and
the generated JavaScript URL to load its module locally. The normal
pluggable static middleware also provides the vendored workers, translations
and external CSS assets under the same resource prefix.

The optional `context` query parameter is one JSON object. The endpoint
validates its bounded flat scalar values and signs them in the challenge
data. It is intentionally **client-requested metadata**, not proof of
authorization, navigation or visit to a particular form. It is not encrypted
and may appear in URLs or logs: do not put sensitive data in it. To determine
the context entirely on the server, a consumer may call `create_challenge()`
from its own controller instead.

The 3.9.0 widget's payload Base64 encoding currently requires ASCII text in
signed metadata. Other form fields are not subject to this restriction.
The widget requires a secure context; use HTTPS (or an appropriately trusted
localhost origin for development). Actual browser, CSP and expiration
refresh behavior are still to be qualified.

## Verify a form in the consumer

Use the expected context from trusted server-side application logic, never
from the submitted form's own context:

```python
from tgext.altcha import verify_solution

result = verify_solution(payload, expected_context={"purpose": "contact"})
if result.verified:
    # Proceed with the application's normal form processing.
    ...
else:
    # Report an appropriate validation error and require a new proof.
    ...
```

The input is the Base64 solution payload returned by the widget. The
structured result provides `verified`, `reason` and authenticated `context`
when available. A successful result already consumes the challenge. An
application-level failure after this point cannot revive it. A mismatched
context is not consumed.

An expected context of None means no context requirement. A dictionary
requires an exact match of the signed fields and JSON scalar values.
Do not send internal diagnostics to untrusted clients. ALTCHA increases
the computational cost of automated requests; it does not replace
authentication, authorization or CSRF protection.

The two public operations require the current TG2 application to have
initialized the pluggable; a missing service raises ConfigurationError.
When using the standard `plug()` path, configured service failures are
startup errors rather than implicit unavailability.

## Framework compatibility and worker deployment

The integration was exercised under Python 3.13.5, TG2 2.5.0,
tgext.pluggable 0.8.5 and Beaker 1.13.0, with the TW2 distributions absent
and subsequently installed. Actual TW2 widget/middleware integration and
production uWSGI/Gevent deployment are separate qualification tasks.

In tgext.pluggable 0.8.5, controller adapter hooks are process-wide and may
attach previous mounts to another application's controller tree. ALTCHA
checks the standard plugged state and the current mount point before
issuing any challenge; requests to an inactive or foreign route are
rejected. Service state and signed challenges remain application-local.

The framework itself can still fail while mounting an earlier nested
path onto another application's root that does not have the required
parent controller. This was reproduced with two heterogeneous applications
in one process. Use separate application processes (or compatible
controller layouts without conflicting nested mount paths) until the
upstream behavior is addressed. ALTCHA does not replace the framework's
controller adapter.
