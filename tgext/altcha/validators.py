"""Optional ToscaWidgets2 validation adapter."""

import tw2.core as twc
from tw2.core.i18n import _

from . import verify_solution
from .configuration import ConfigurationError


class AltchaValidator(twc.Validator):
    """Verify and atomically consume the submitted proof.

    Use the same trusted expected context when issuing the challenge. A
    successful proof is omitted from the validated form data, like TW2's
    BlankValidator; it must not be submitted or validated a second time.
    """

    required = True
    strip = False
    if_empty = twc.EmptyField
    expected_context = None

    msgs = {
        "required": _("Complete the ALTCHA verification."),
        "altcha_invalid": _("ALTCHA verification failed. Please try again."),
        "altcha_expired": _("ALTCHA verification has expired. Please verify again."),
        "altcha_used": _("ALTCHA verification has already been used. Please verify again."),
        "altcha_unavailable": _("ALTCHA verification is temporarily unavailable. Please try again."),
    }

    def _convert_to_python(self, value, state=None):
        try:
            result = verify_solution(value, expected_context=self.expected_context)
        except ConfigurationError:
            raise twc.ValidationError("altcha_unavailable", self) from None

        if result.verified:
            return twc.EmptyField

        # Do not expose cryptographic/storage diagnostics to an HTTP client.
        key = {
            "missing_payload": "required",
            "expired": "altcha_expired",
            "already_used": "altcha_used",
            "storage_error": "altcha_unavailable",
        }.get(result.reason, "altcha_invalid")
        raise twc.ValidationError(key, self)

    def _convert_from_python(self, value, state=None):
        # A consumed or invalid submitted proof is never redisplayed.
        return ""
