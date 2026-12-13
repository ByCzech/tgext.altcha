tgext.altcha
===========

tgext.altcha is a TurboGears2 extension

Installing
-------------------------------

tgext.altcha can be installed from pypi::

    pip install tgext.altcha

should just work for most of the users.

Enabling
-------------------------------

To enable tgext.altcha put inside your application
``config/app_cfg.py`` the following::

    import tgext.altcha
    tgext.altcha.plugme(base_config)

or you can use ``tgext.pluggable`` when available::

    from tgext.pluggable import plug
    plug(base_config, 'tgext.altcha')
