"""ALTCHA integration for TurboGears2."""


def plugme(configurator, options=None):
    """Entry point for tgext.pluggable."""
    return dict(appid='tgext.altcha')
