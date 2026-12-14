"""Entrypoint loaded by the isolated uWSGI qualification process."""

import os
from pathlib import Path

from .app import make_app

application = make_app(
    Path(os.environ["ALTCHA_QUALIFICATION_DIR"]),
    os.environ["ALTCHA_QUALIFICATION_SECRET"],
    os.environ["ALTCHA_QUALIFICATION_TOKEN"],
)
