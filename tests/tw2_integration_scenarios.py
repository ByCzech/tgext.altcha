"""Real TG2/TW2 WSGI fixture, also used by the manual browser smoke test."""

import importlib
from html import escape
from html.parser import HTMLParser
import json
import secrets
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from tg import MinimalApplicationConfigurator
from tgext.pluggable import plug
import tw2.core as twc

from tg_integration_scenarios import request, solve

ROOT_SOURCE = '''
import json
from html import escape
from tg import TGController, expose, request, url
from tgext.pluggable import plug_url
from tw2.forms import ListForm, TextField
import tw2.core as twc
from tgext.altcha import verify_solution
from tgext.altcha.widgets import AltchaField

class ContactForm(ListForm):
    id = "contact"
    sender = TextField()
    message = TextField(validator=twc.Validator(required=True))
    captcha = AltchaField(context={"purpose": "contact"}, auto="onsubmit",
                          display_mode="invisible", configuration={"minDuration": 100})

class OtherForm(ListForm):
    id = "other"
    captcha = AltchaField(context={"purpose": "other"})

class ToolsController(TGController):
    pass

def head():
    nonce = request.environ.get("altcha.test_csp_nonce")
    return ('<head><meta name="csp-nonce" content="' + escape(nonce, quote=True) + '">') if nonce else "<head>"

class RootController(TGController):
    tools = ToolsController()

    @expose()
    def index(self):
        return self._render()

    def _render(self):
        return ("<html>" + head() + "</head><body>" +
                str(ContactForm.display(action=url("/contact"))) +
                str(OtherForm.display(action=url("/other"))) +
                "</body></html>")

    @expose()
    def contact(self, **kw):
        try:
            data = ContactForm.validate(request.POST)
        except twc.ValidationError:
            return self._render()
        return "<html><body><pre id='result'>" + escape(json.dumps(data)) + "</pre></body></html>"

    @expose()
    def plain(self, mode="manual", **kw):
        if mode not in ("manual", "onsubmit", "invisible"):
            return "Invalid test mode"
        if request.method == "POST":
            result = verify_solution(request.POST.get("altcha"),
                                     expected_context={"purpose": "plain"})
            return "<html><body><pre id='result'>" + str(result.verified) + "</pre></body></html>"
        challenge = plug_url("tgext.altcha", "/challenge",
            params={"context": json.dumps({"purpose": "plain"})})
        attrs = (' auto="onsubmit"' if mode != "manual" else "")
        if mode == "invisible":
            attrs += ' display="invisible"'
        script = url("/_pluggable/tgext.altcha/js/altcha-form.js")
        return ("<html>" + head() + "<script type='module' src='" + escape(script, quote=True) +
                "'></script></head><body><form method='post'>"
                "<input name='message' value='hello'>"
                "<altcha-widget name='altcha' data-tgext-altcha='true' challenge='" +
                escape(challenge, quote=True) + "'" + attrs +
                "></altcha-widget><button type='submit'>Send</button></form></body></html>")
'''


def make_app(root, engine="kajiki", ttl=180, mount="tools.captcha", csp=False):
    name = "tw2_fixture"
    package = root / name
    (package / "controllers").mkdir(parents=True)
    (package / "__init__.py").touch()
    (package / "controllers/__init__.py").touch()
    (package / "controllers/root.py").write_text(ROOT_SOURCE, encoding="utf-8")
    sys.path.insert(0, str(root))
    importlib.invalidate_caches()
    config = MinimalApplicationConfigurator()
    config.update_blueprint({
        "package": importlib.import_module(name),
        "renderers": ["json"], "default_renderer": "json",
        "altcha.storage_dir": str(root / "replay"),
        "altcha.hmac_secret": "test-secret-not-for-production",
        "altcha.cost": 20, "altcha.counter_min": 2, "altcha.counter_max": 8,
        "altcha.challenge_ttl": ttl,
    })
    plug(config, "tgext.altcha", appid=mount)
    app = config.make_wsgi_app(wrap_app=lambda app: twc.make_middleware(
        app, preferred_rendering_engines=[engine], default_engine=engine))
    if not csp:
        return app

    # Test-only CSP middleware. The main bundle supports a style nonce via
    # meta[name=csp-nonce]; its embedded workers use blob: URLs.
    def with_csp(environ, start_response):
        nonce = secrets.token_urlsafe(24)
        environ["altcha.test_csp_nonce"] = nonce
        policy = ("default-src 'none'; script-src 'self'; "
                  f"style-src 'self' 'nonce-{nonce}'; worker-src blob:; "
                  "connect-src 'self'; img-src 'self' data:; font-src 'self'; "
                  "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        def start_with_csp(status, headers, exc_info=None):
            return start_response(status, headers + [("Content-Security-Policy", policy)], exc_info)
        return app(environ, start_with_csp)

    return with_csp


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.widgets = []
        self.scripts = []
        self.inputs = []
        self.meta = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "altcha-widget":
            self.widgets.append(dict(attrs))
        elif tag == "script":
            self.scripts.append(dict(attrs))
        elif tag == "input":
            self.inputs.append(dict(attrs))
        elif tag == "meta":
            self.meta.append(dict(attrs))

    def handle_startendtag(self, tag, attrs):
        assert tag != "altcha-widget", "custom element must not be self-closing"
        self.handle_starttag(tag, attrs)


def check_app(root, engine, csp=False):
    app = make_app(root, engine=engine, csp=csp)
    prefix = "/reverse/proxy"
    response = request(app, "/", prefix=prefix)
    assert response.status_int == 200, response.text
    page = Page(response.text)
    if csp:
        policy = response.headers["Content-Security-Policy"]
        nonce, = [m["content"] for m in page.meta if m.get("name") == "csp-nonce"]
        assert f"'nonce-{nonce}'" in policy and "worker-src blob:" in policy
        assert "'unsafe-inline'" not in policy and "'unsafe-eval'" not in policy
        second = request(app, "/", prefix=prefix)
        next_nonce, = [m["content"] for m in Page(second.text).meta if m.get("name") == "csp-nonce"]
        assert next_nonce != nonce
        assert f"'nonce-{next_nonce}'" in second.headers["Content-Security-Policy"]
    assert len(page.widgets) == 2, response.text
    contact, other = page.widgets
    for widget, name in zip(page.widgets, ("contact", "other")):
        assert widget["name"] == widget["id"] == name + ":captcha", widget
        assert "value" not in widget, widget
        assert widget["data-tgext-altcha"] == "true"
        challenge = urlsplit(widget["challenge"])
        assert challenge.path == prefix + "/tools/captcha/challenge", challenge
        assert json.loads(parse_qs(challenge.query)["context"][0]) == {"purpose": name}
    assert contact["auto"] == "onsubmit" and contact["display"] == "invisible"
    assert json.loads(contact["configuration"]) == {"minDuration": 100}
    assert not {"auto", "display", "configuration", "theme", "language", "type", "workers"} & other.keys(), other
    scripts = [s for s in page.scripts if s.get("src", "").endswith("/altcha-form.js")]
    assert len(scripts) == 1, page.scripts
    assert scripts[0]["type"] == "module"
    static = scripts[0]["src"]
    assert static == prefix + "/_pluggable/tgext.altcha/js/altcha-form.js"
    assert request(app, static.removeprefix(prefix), prefix=prefix).status_int == 200

    def proof(widget):
        response = request(app, widget["challenge"].removeprefix(prefix), prefix=prefix)
        assert response.status_int == 200, response.text
        return solve(response.json)

    def submit(payload, message="hello"):
        return request(app, "/contact", method="POST", prefix=prefix, post={
            "contact:sender": "Alice", "contact:message": message, "contact:captcha": payload,
        })

    payload = proof(contact)
    response = submit(payload, message="")
    assert response.status_int == 200, response.text
    rendered = Page(response.text)
    assert len(rendered.widgets) == 2, response.text
    assert any(i.get("name") == "contact:sender" and i.get("value") == "Alice" for i in rendered.inputs), response.text
    assert payload not in response.text
    assert all("value" not in w for w in rendered.widgets)
    response = submit(payload)
    assert len(Page(response.text).widgets) == 2, response.text
    response = submit(proof(other))
    assert len(Page(response.text).widgets) == 2, response.text
    response = submit(proof(contact))
    assert 'id=\'result\'' in response.text, response.text
    assert '"captcha"' not in response.text, response.text
    assert "Alice" in response.text and "hello" in response.text

    # The ordinary HTML fixture supports a private form submission as well.
    plain = request(app, "/plain?mode=invisible", prefix=prefix)
    widget, = Page(plain.text).widgets
    assert widget["display"] == "invisible"
    response = request(app, "/plain?mode=invisible", method="POST", prefix=prefix,
                       post={"altcha": proof(widget), "message": "hello"})
    assert ">True</pre>" in response.text, response.text


if __name__ == "__main__":
    with TemporaryDirectory(prefix="altcha-tw2-") as root:
        check_app(Path(root), sys.argv[1], csp="--csp" in sys.argv[2:])
