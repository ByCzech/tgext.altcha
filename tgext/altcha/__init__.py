"""ALTCHA integration for TurboGears2."""

from .service import VerificationResult
from .tg_integration import _current_service, register_service as _register_service


__all__ = ["create_challenge", "verify_solution"]


def plugme(configurator, options=None):
    """Entry point for tgext.pluggable."""
    _register_service(configurator)
    return dict(appid="altcha")


def create_challenge(context=None) -> dict:
    """Create a signed challenge using the current TG2 application."""
    return _current_service().create_challenge(context=context)


def verify_solution(payload, expected_context=None) -> VerificationResult:
    """Verify a solution and atomically consume it in the current application."""
    return _current_service().verify_solution(payload, expected_context=expected_context)
