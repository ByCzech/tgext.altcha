tgext.altcha
============

ALTCHA Proof-of-Work v2 CAPTCHA integration for TurboGears2.

The core server service provides locally generated challenges, signed
application context and atomic replay protection. It uses the upstream
ALTCHA Python library and the vendored ALTCHA widget without Sentinel,
external API keys or a CDN.

Installation
------------

Install the development package from its source tree::

    pip install .

For a Debian 13 source and binary package, see
`Debian build instructions <docs/debian-packaging.md>`_.

The optional TW2 dependency set can be installed with::

    pip install '.[tw2]'

The optional ``tgext.altcha.widgets.AltchaField`` and
``tgext.altcha.validators.AltchaValidator`` integrate with ToscaWidgets2.
The core service and ordinary HTML integration do not require TW2.

Activation
----------

Plug ALTCHA into the host TG2 application's configuration::

    from tgext.pluggable import plug

    plug(base_config, 'tgext.altcha')

Supply the mandatory `altcha.*` deployment settings. The default challenge
endpoint mount is ``/altcha/challenge`` (subject to the application's URL
prefix and custom mount point).

Use the package-level Python API in the host application::

    from tgext.altcha import create_challenge, verify_solution

For details see `TG2 and HTML integration <docs/tg2-integration.md>`_,
`TW2 integration <docs/tw2-integration.md>`_ and
`Replay storage <docs/replay-storage.md>`_. See also
`PoW benchmark and browser qualification <docs/pow-benchmark.md>`_ and
`uWSGI qualification <docs/uwsgi-qualification.md>`_.

The initial difficulty profile is based on desktop/mobile benchmarks, and
Chromium fixture tests passed with and without CSP. Deployment and release
qualification remain outstanding.
