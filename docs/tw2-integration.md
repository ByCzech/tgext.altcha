# ToscaWidgets2 integration

Install the optional dependency set (`pip install '.[tw2]'`) or the
corresponding distribution packages, and activate the pluggable in the
host application as described in [TG2 integration](tg2-integration.md).
The core server API and ordinary HTML integration do not import TW2.

## Standard form field

Define a field in an ordinary TW2 form using the usual field name or ID:

```python
from tw2.forms import ListForm, TextField
from tgext.altcha.widgets import AltchaField

class ContactForm(ListForm):
    id = "contact"
    message = TextField()
    captcha = AltchaField(context={"purpose": "contact"})
```

The field uses TW2's normal compound names/IDs, validation and resource
registration. It generates the challenge URL for the active application's
mount and URL prefix. Multiple fields/forms share one module script per
page. No separate JavaScript inclusion is required if native TW2 resource
injection is enabled.

For automatic verification on submission, optionally with invisible
display:

```python
captcha = AltchaField(
    context={"purpose": "contact"},
    auto="onsubmit",
    display_mode="invisible",
)
```

The parameter is called `display_mode` because `display()` is a standard
TW2 widget method; the HTML attribute is the upstream `display`. Other
explicit options include `type`, `language`, `theme` and `workers`; omitted
values leave the upstream defaults unchanged. Additional JSON-compatible
upstream options can be passed in `configuration`, for example
`configuration={"minDuration": 200}`. The integration owns the challenge
URL, name, form association and server-side validation flow, so
`challenge`, `name`, `form`, `verifyUrl` and `setCookie` are not accepted
in that dictionary. Use trusted application configuration only.

The fixed `context` is defined on the field and is used for both issuance
and server validation. If no context is supplied, a custom AltchaValidator's
expected context is used. An unspecified context on both means no context
requirement. Use distinct purpose values for forms that must not accept
each other's proofs. Context is visible to the client; see the ASCII
restriction in [TG2 integration](tg2-integration.md).

## Validation and form redisplay

The default `AltchaValidator` is required and invokes the common
replay-protected service. A standalone validator, including subclasses,
can be imported from `tgext.altcha.validators`. Configure its
`expected_context` consistently with the challenge being issued.

On successful verification the proof is consumed and omitted from the
validated form data (TW2's EmptyField sentinel); the application must not
call `verify_solution()` again on it. Validation errors use TW2's normal
message mechanism and translation hook. The widget's own strings come
from the bundled multilingual upstream module. An application can
customize server-side messages through a validator subclass.

If another field is invalid or application processing fails after
verification, a new proof is required. When the form is redisplayed,
TW2 preserves eligible input values and errors while AltchaField clears
the old payload. If a proof expires on the page, the local opt-in
JavaScript handler calls the upstream widget's reset method. It does not
solve in the background. HTML password and file fields retain their usual
framework-specific behavior.

A consumer's form-specific validation, CSRF protection and permission
checks remain the consumer's responsibility.

## Middleware and template engines

Use the host application's existing TW2 middleware. For a minimal TG2
2.5 application without it, the standard configurator's `wrap_app`
hook can be used, for example:

```python
import tw2.core as twc

app = base_config.make_wsgi_app(
    wrap_app=lambda app: twc.make_middleware(
        app, preferred_rendering_engines=["kajiki"], default_engine="kajiki"
    )
)
```

Do not add a second middleware if the application already provides TW2.
Install whichever supported template engine the host uses. Kajiki,
Genshi, Mako and Jinja2 templates are supplied for the field and module
resource. With TG2 2.5, wrapping the final WSGI application in TW2
middleware instead may miss resource injection when the response is a
generator; the example installs the middleware inside the normal TG2
stack.

## Tests

The automated WSGI tests exercise real forms, custom mounts and URL
prefixes, multiple widgets, module resource deduplication, successful
validation, wrong context, replay after another field fails and form
redisplay. They skip unavailable optional template engines or TW2.

For real Chromium verification, install Playwright and its Chromium
browser in a development environment with the TW2 extra and Kajiki.
For a system Chromium installation set `ALTCHA_CHROMIUM_EXECUTABLE` to
its executable path.

```sh
PYTHONPATH=. python3 tests/browser_smoke.py
```

This launches a loopback-only test application with deliberately trivial
PoW parameters. It checks manual, on-submit and invisible modes,
expiration without background solving, and TW2 redisplay. This is a
separate manual test, not a required runtime dependency or part of the
normal unittest suite. The script also accepts `--csp` and
`--engine chromium|firefox|webkit` for compatible browser installations.
See [browser qualification and PBKDF2 benchmarking](pow-benchmark.md)
for commands, limitations and the candidate CSP policy. The maintainer's
Chromium runs passed with and without that CSP on localhost. Actual
consumer deployments and their HTTPS/CSP policies remain to be qualified.
