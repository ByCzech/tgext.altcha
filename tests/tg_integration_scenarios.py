"""Run real TG2 WSGI applications in an independent test process.

TG2 and tgext.pluggable register process-wide hooks, so separate scenarios
must not reset or depend on private framework state.
"""

import importlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

import altcha
from tg import AppConfig, MinimalApplicationConfigurator
from tgext.pluggable import plug
from webob import Request

import tgext.altcha
from tgext.altcha.configuration import ConfigurationError, MAX_CONTEXT_BYTES
from tgext.altcha.storage import StorageError


SECRET = "test-secret-not-for-production"
CONTEXT = {"purpose": "registration"}
STATIC_BASE = "/_pluggable/tgext.altcha/js/altcha/"
PACKAGE_ROOT = Path(tgext.altcha.__file__).resolve().parent


# This is a test-only application, including a consumer's private form
# processing operation. tgext.altcha itself has no verification endpoint.
ROOT_SOURCE = '''
from tg import TGController, abort, expose, url
from tgext.pluggable import plugged, plug_url
from tgext.altcha import create_challenge, verify_solution
from tgext.altcha.configuration import ConfigurationError

class ToolsController(TGController):
    pass

class RootController(TGController):
    tools = ToolsController()

    @expose("json")
    def index(self):
        enabled = "tgext.altcha" in plugged()
        data = {"plugged": enabled}
        if enabled:
            data["challenge_url"] = plug_url("tgext.altcha", "/challenge")
            data["static_url"] = url("/_pluggable/tgext.altcha/js/altcha/main/altcha.js")
        return data

    @expose("json")
    def test_issue(self):
        try:
            return create_challenge(context={"purpose": "registration"})
        except ConfigurationError:
            abort(503, passthrough="json")

    @expose("json")
    def test_submit(self, payload=None):
        try:
            result = verify_solution(payload, expected_context={"purpose": "registration"})
        except ConfigurationError:
            abort(503, passthrough="json")
        return {"verified": result.verified, "reason": result.reason, "context": result.context}
'''


def fixture_package(root, name):
    package = root / name
    (package / "controllers").mkdir(parents=True)
    (package / "__init__.py").touch()
    (package / "controllers/__init__.py").touch()
    (package / "controllers/root.py").write_text(ROOT_SOURCE, encoding="utf-8")
    importlib.invalidate_caches()
    return importlib.import_module(name)


def make_app(root, name, *, legacy=False, enabled=True, mount=None, pow_defaults=False, **overrides):
    package = fixture_package(root, name)
    settings = {
        "package": package,
        "renderers": ["json"],
        "default_renderer": "json",
        "altcha.storage_dir": str(root / (name + "-replay")),
        "altcha.hmac_secret": SECRET,
    }
    if not pow_defaults:
        settings.update({"altcha.cost": "20", "altcha.counter_min": "2", "altcha.counter_max": "8"})
    settings.update(overrides)
    if legacy:
        configurator = AppConfig(minimal=True, **settings)
    else:
        configurator = MinimalApplicationConfigurator()
        configurator.update_blueprint(settings)
    if enabled:
        plug(configurator, "tgext.altcha", appid=mount)
    if legacy:
        return configurator.setup_tg_wsgi_app()()
    return configurator.make_wsgi_app()


def request(app, path, *, method="GET", prefix="", post=None):
    req = Request.blank(path, method=method, **({"POST": post} if post is not None else {}))
    req.script_name = prefix
    response = req.get_response(app)
    # Finish the WSGI iterator before the next request so TG2 releases its
    # request-local registry in the correct order.
    _ = response.body
    return response


def no_store(response):
    assert "no-store" in response.headers.get("Cache-Control", ""), response.headers


def with_context(path, context=CONTEXT):
    return path + "?" + urlencode({"context": json.dumps(context)})


def solve(challenge):
    challenge = altcha.Challenge.from_dict(challenge)
    solution = altcha.solve_challenge(challenge)
    assert solution is not None
    return altcha.Payload(challenge, solution).to_base64()


def submit(app, payload):
    response = request(app, "/test_submit", method="POST", post={"payload": payload})
    assert response.status_int == 200, response.text
    return response.json


def check_app(root, *, legacy=False, mount=None):
    app = make_app(root, "fixture", legacy=legacy, mount=mount)
    mount_path = "/altcha" if mount is None else "/" + mount.replace(".", "/")
    path = mount_path + "/challenge"
    prefix = "/reverse/proxy"
    links = request(app, "/", prefix=prefix).json
    assert links == {
        "plugged": True,
        "challenge_url": prefix + path,
        "static_url": prefix + STATIC_BASE + "main/altcha.js",
    }, links

    one = request(app, path, prefix=prefix)
    two = request(app, path, prefix=prefix)
    for response in (one, two):
        assert response.status_int == 200, response.text
        assert response.content_type == "application/json"
        assert "data" not in response.json["parameters"]
        no_store(response)
    assert one.json["signature"] != two.json["signature"]

    response = request(app, with_context(path), prefix=prefix)
    assert response.status_int == 200
    assert response.json["parameters"]["data"] == CONTEXT
    no_store(response)
    payload = solve(response.json)
    assert submit(app, payload) == {"verified": True, "reason": "valid", "context": CONTEXT}
    assert submit(app, payload)["reason"] == "already_used"

    # Exercise the package-level create_challenge API separately, as used
    # by consumers that provide their own server-determined context.
    consumer = request(app, "/test_issue")
    assert consumer.status_int == 200
    assert submit(app, solve(consumer.json))["verified"]

    for asset in ("main/altcha.js", "external/altcha.css", "workers/pbkdf2.js", "i18n/cs.js"):
        res = request(app, STATIC_BASE + asset, prefix=prefix)
        assert res.status_int == 200, res.status
        assert res.body == (PACKAGE_ROOT / "public/js/altcha" / asset).read_bytes()
        if asset.endswith(".js"):
            assert res.content_type in ("text/javascript", "application/javascript")
        if asset.endswith(".css"):
            assert res.content_type == "text/css"

    # Endpoint input handling never exposes details of the parser.
    malformed = [
        "not-json", "null", "[]", '{"x":NaN}', '{"x":1,"x":2}',
        '{"text":"\u010d"}', '{"nested":{"x":1}}',
        '{"x":"' + "a" * MAX_CONTEXT_BYTES + '"}',
    ]
    for value in malformed:
        res = request(app, path + "?" + urlencode({"context": value}))
        assert res.status_int == 400, (value, res.status, res.text)
        no_store(res)
    res = request(app, path + "?context=%7B%7D&context=%7B%7D")
    assert res.status_int == 400
    no_store(res)

    for method in ("POST", "HEAD", "PUT", "DELETE"):
        res = request(app, path, method=method)
        assert res.status_int == 405, (method, res.status)
        assert res.headers.get("Allow") == "GET"
        no_store(res)
    assert request(app, mount_path + "/verify_solution").status_int == 404


def check_default_difficulty(root):
    app = make_app(root, "defaults", pow_defaults=True)
    response = request(app, with_context("/altcha/challenge"))
    assert response.status_int == 200
    challenge = altcha.Challenge.from_dict(response.json)
    assert challenge.parameters.algorithm == "PBKDF2/SHA-256"
    assert challenge.parameters.cost == 1000
    solution = altcha.solve_challenge(challenge)
    assert solution is not None and 1000 <= solution.counter <= 4000
    proof = altcha.Payload(challenge, solution).to_base64()
    assert submit(app, proof)["verified"]
    assert submit(app, proof)["reason"] == "already_used"


def check_multiple(root, *, legacy=False):
    # The standard pluggable adapter in 0.8.5 may attach previous mounts
    # to a new application's controller. Validate the active mount guard.
    first = make_app(root, "first", legacy=legacy)
    second = make_app(root, "second", mount="tools.captcha", legacy=legacy,
                      **{"altcha.hmac_secret": "independent-test-secret"})
    unplugged = make_app(root, "unplugged", enabled=False, legacy=legacy)
    for app, allowed in ((first, "/altcha/challenge"), (second, "/tools/captcha/challenge"),
                         (unplugged, None)):
        for path in ("/altcha/challenge", "/tools/captcha/challenge"):
            response = request(app, path)
            assert response.status_int == (200 if path == allowed else 404), (path, response.status)

    one = solve(request(first, with_context("/altcha/challenge")).json)
    two = solve(request(second, with_context("/tools/captcha/challenge")).json)
    assert submit(second, one)["reason"] == "invalid_signature"
    assert submit(first, two)["reason"] == "invalid_signature"
    assert submit(first, one)["verified"]
    assert submit(second, two)["verified"]
    assert submit(first, one)["reason"] == "already_used"
    assert submit(second, two)["reason"] == "already_used"
    assert request(unplugged, "/").json == {"plugged": False}
    assert request(unplugged, "/test_issue").status_int == 503
    assert request(unplugged, "/test_submit", method="POST", post={"payload": one}).status_int == 503


def check_bad_config(root, *, legacy=False, storage=False):
    overrides = {"altcha.hmac_secret": ""} if not storage else {
        "altcha.storage_dir": str(root / "missing-parent" / "replay")
    }
    try:
        make_app(root, "invalid", legacy=legacy, **overrides)
    except (StorageError if storage else ConfigurationError):
        return
    raise AssertionError("TG2 startup silently accepted invalid ALTCHA configuration")


if __name__ == "__main__":
    scenario = sys.argv[1]
    with TemporaryDirectory() as directory:
        root = Path(directory)
        sys.path.insert(0, directory)
        if scenario == "modern":
            check_app(root)
        elif scenario == "legacy":
            check_app(root, legacy=True, mount="tools.captcha")
        elif scenario == "defaults":
            check_default_difficulty(root)
        elif scenario == "multi":
            check_multiple(root)
        elif scenario == "multi_legacy":
            check_multiple(root, legacy=True)
        elif scenario == "bad_modern":
            check_bad_config(root)
        elif scenario == "bad_legacy":
            check_bad_config(root, legacy=True)
        elif scenario == "bad_storage":
            check_bad_config(root, storage=True)
        else:
            raise AssertionError("Unknown test scenario")
