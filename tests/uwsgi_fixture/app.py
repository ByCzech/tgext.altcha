"""Create a disposable TG2 application for deployment qualification."""

from hmac import compare_digest
from pathlib import Path

from pkgutil import extend_path
import tgext

# Test-only compatibility with Debian packages installing a regular tgext
# initializer. Runtime tgext.altcha remains a native PEP 420 namespace.
tgext.__path__ = extend_path(tgext.__path__, tgext.__name__)

from tg import MinimalApplicationConfigurator
from tgext.pluggable import plug

import uwsgi_fixture


def make_app(root, secret, token):
    config = MinimalApplicationConfigurator()
    config.update_blueprint({
        "package": uwsgi_fixture,
        "renderers": ["json"],
        "default_renderer": "json",
        "altcha.storage_dir": str(Path(root) / "replay"),
        "altcha.hmac_secret": secret,
        # Low test-only difficulty; the qualification measures replay and
        # process lifecycle, not cryptographic throughput.
        "altcha.cost": 20,
        "altcha.counter_min": 2,
        "altcha.counter_max": 8,
        "altcha.challenge_ttl": 180,
    })
    plug(config, "tgext.altcha")
    app = config.make_wsgi_app()

    def private_app(environ, start_response):
        if not compare_digest(environ.get("HTTP_X_ALTCHA_TEST_TOKEN", ""), token):
            start_response("403 Forbidden", [("Content-Type", "text/plain")])
            return [b"Private test fixture"]
        return app(environ, start_response)

    return private_app
