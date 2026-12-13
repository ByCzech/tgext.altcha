"""Internal deterministic ALTCHA PoW v2 adapter.

This layer does not consume challenges. Only the future service that performs
replay protection may expose successful validation to consumers.
"""

import json
import math
import secrets
import time

import altcha

from .configuration import MAX_CONTEXT_BYTES, MAX_TIMESTAMP, PowSettings


KEY_LENGTH = 32
KEY_PREFIX_LENGTH = KEY_LENGTH // 2


def _validated_context(context):
    """Validate and copy a flat JSON record for the widget's signed data.

    The upstream widget uses btoa(JSON.stringify(payload)), not UTF-8 Base64.
    Restrict text to ASCII for reliable wire interoperability. JSON numbers
    must be finite and within the JavaScript safe integer magnitude.
    """
    if context is None:
        return None
    if type(context) is not dict:
        raise ValueError("ALTCHA context must be a flat JSON object")
    for key, value in context.items():
        if type(key) is not str or not key.isascii() or key == "__proto__":
            raise ValueError("Invalid ALTCHA context key")
        if value is None or type(value) is bool:
            continue
        if type(value) is str and value.isascii():
            continue
        if type(value) is int and -MAX_TIMESTAMP <= value <= MAX_TIMESTAMP:
            continue
        if (type(value) is float and math.isfinite(value)
                and -MAX_TIMESTAMP <= value <= MAX_TIMESTAMP):
            continue
        raise ValueError("Invalid ALTCHA context value")
    encoded = json.dumps(context, ensure_ascii=True, separators=(",", ":"))
    if len(encoded) > MAX_CONTEXT_BYTES:
        raise ValueError("ALTCHA context is too large")
    return context.copy()


class PowAdapter:
    """Create challenges using the upstream cryptographic implementation."""

    def __init__(self, settings: PowSettings):
        self._settings = settings

    def create_challenge(self, context=None) -> dict:
        """Generate a signed challenge without accessing replay storage."""
        settings = self._settings
        context = _validated_context(context)
        counter = settings.counter_min + secrets.randbelow(
            settings.counter_max - settings.counter_min + 1
        )
        expires_at = int(time.time()) + settings.challenge_ttl
        return altcha.create_challenge(
            algorithm=settings.algorithm,
            cost=settings.cost,
            counter=counter,
            counter_mode="uint32",
            key_length=KEY_LENGTH,
            key_prefix_length=KEY_PREFIX_LENGTH,
            expires_at=expires_at,
            data=context,
            hmac_secret=settings.hmac_secret,
        ).to_dict()
