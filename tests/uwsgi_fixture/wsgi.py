"""Entrypoint loaded by the isolated uWSGI qualification process."""

import os

# Some modular uWSGI builds perform --gevent-monkey-patch only after
# importing the WSGI application. TG2 creates its thread-local proxies
# during import; patch before importing TG2 or our fixture app.
if os.environ.get("ALTCHA_QUALIFICATION_PROFILE") == "gevent":
    from gevent import monkey
    monkey.patch_all()

from pathlib import Path

from .app import make_app

application = make_app(
    Path(os.environ["ALTCHA_QUALIFICATION_DIR"]),
    os.environ["ALTCHA_QUALIFICATION_SECRET"],
    os.environ["ALTCHA_QUALIFICATION_TOKEN"],
)
