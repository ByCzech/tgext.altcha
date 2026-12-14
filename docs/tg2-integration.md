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
| `altcha.cost` | 1000 (positive integer) |
| `altcha.counter_min` | 1000 (positive inclusive minimum) |
| `altcha.counter_max` | 4000 (inclusive maximum) |
| `altcha.challenge_ttl` | 180 seconds |
| `altcha.storage_dir` | Required private application directory |
| `altcha.storage_cleanup_interval` | 60 seconds |

Generate a private secret, for example with
`python3 -c 'import secrets; print(secrets.token_hex(32))'`.
Keep it stable and shared among the workers of a single application, and
use independent secrets for independent security domains. Do not put the
secret in client-side data or public configuration files.

The initial difficulty profile is based on desktop and mobile measurements:
PBKDF2/SHA-256, cost 1000 and inclusive counter range 1000..4000. Explicit
values override the defaults, and invalid explicit settings fail startup.
Tune these values for the deployment's workload and slower clients; the
benchmarks do not guarantee a particular wall-clock time or attack cost.
Use the [PBKDF2 benchmark](pow-benchmark.md) to qualify changes. Very low
test values used in the smoke tests are not recommended production settings.
The widget keeps its upstream worker default unless explicitly configured;
four workers is a useful starting point based on these measurements.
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
widget_js_url = url("/_pluggable/tgext.altcha/js/altcha-form.js")
```

In an ordinary HTML template, render the generated URLs using the template
engine's normal HTML escaping (the example uses illustrative literal URLs):

```html
<script type="module" src="/_pluggable/tgext.altcha/js/altcha-form.js"></script>
<form method="post" action="/contact">
    <textarea name="message"></textarea>
    <altcha-widget name="altcha"
                   challenge="/altcha/challenge?context=%7B%22purpose%22%3A%22contact%22%7D"
                   data-tgext-altcha="true"></altcha-widget>
    <button type="submit">Send</button>
</form>
```

The upstream v3 widget uses `challenge`, not the older `challengeurl`
attribute. The integration module loads the unchanged multilingual widget,
and the normal pluggable static middleware provides the vendored workers,
translations and external CSS assets under the same resource prefix.
No third-party CDN or separate JavaScript API is required.

Omit mode attributes to keep the upstream defaults (manual checkbox).
Set `auto="onsubmit"` for automatic verification on form submission; add
`display="invisible"` for the invisible mode. The integration's
`data-tgext-altcha` marker opts a widget into resetting expired proofs:
the handler calls the upstream `reset()` on expiry to restore the
unverified state, clears the old payload and leaves other form inputs alone.
It does not issue or solve another challenge in the background. The next
checkbox click or on-submit attempt obtains a fresh challenge. This
addresses the upstream on-submit handler's UNVERIFIED-only check.

The consumer verifies the submitted field's value (`altcha` in this
example). On validation failure render a fresh widget, never repopulate a
submitted proof. For AJAX forms, use a fresh widget or call its upstream
`reset()` after the request has consumed a proof, including when subsequent
application validation failed. Use ordinary framework form handling to
preserve eligible fields; passwords and file uploads need special care.
The optional [TW2 integration](tw2-integration.md) provides the field,
validator and module resource automatically.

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
localhost origin for development). Ordinary HTTP on an intranet host is not a substitute for HTTPS. The Chromium smoke test passed on localhost with and without the candidate
CSP; the vendored widget uses inline styling and blob workers, so qualify
the actual host policy and HTTPS rather than assuming an arbitrary strict
CSP will work. The [browser/CSP test](pow-benchmark.md#real-form-and-csp-qualification)
exercises a candidate nonce-based policy without changing production headers.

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
and subsequently installed. Actual WSGI tests also cover TW2 widget and
validator integration; browser and deployment tests are documented separately. The maintainer's
Chromium fixture passed; actual consumer and Debian production deployment
qualification remain outstanding.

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
