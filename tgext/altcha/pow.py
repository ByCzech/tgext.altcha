"""Internal deterministic ALTCHA PoW v2 adapter.

This layer does not consume challenges. Only the future service that performs
replay protection may expose successful validation to consumers.
"""

import base64
import binascii
from dataclasses import dataclass, field
import json
import math
import re
import secrets
import time

import altcha

from .configuration import (
    MAX_CONTEXT_BYTES,
    MAX_PAYLOAD_BYTES,
    MAX_TIMESTAMP,
    PowSettings,
)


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


@dataclass(frozen=True)
class ProofResult:
    """Internal proof result; a valid proof has NOT yet been consumed."""

    reason: str
    challenge_id: str | None = field(default=None, repr=False)
    expires_at: int | None = None
    context: dict | None = field(default=None, repr=False)

    @property
    def verified(self) -> bool:
        return self.reason == "valid"


class _InvalidProof(ValueError):
    """A malformed or disallowed submitted proof."""


def _unique_object(pairs):
    # Ambiguous JSON must not have differing meanings for different parsers.
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON object member")
        obj[key] = value
    return obj


def _reject_constant(_value):
    raise ValueError("Non-finite JSON number")


def _decode_payload(payload):
    if payload is None or (type(payload) in (str, bytes) and not payload):
        raise _InvalidProof("missing_payload")
    if type(payload) not in (str, bytes) or len(payload) > MAX_PAYLOAD_BYTES:
        raise _InvalidProof("invalid_payload")
    try:
        decoded = base64.b64decode(payload, validate=True).decode("utf-8")
        return json.loads(decoded, object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except (binascii.Error, ValueError, RecursionError):
        raise _InvalidProof("invalid_payload") from None


_HEX32 = re.compile(r"[0-9a-f]{32}")
_HEX64 = re.compile(r"[0-9a-f]{64}")


def _is_hex(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _validate_parameters(parameters, settings):
    required = {"algorithm", "cost", "keyLength", "keyPrefix", "nonce", "salt", "expiresAt"}
    if (type(parameters) is not dict
            or not required <= parameters.keys() <= required | {"data"}):
        raise _InvalidProof("invalid_parameters")

    if parameters["algorithm"] != settings.algorithm:
        raise _InvalidProof("unsupported_algorithm")
    if (type(parameters["cost"]) is not int
            or parameters["cost"] != settings.cost
            or type(parameters["keyLength"]) is not int
            or parameters["keyLength"] != KEY_LENGTH
            or not _is_hex(parameters["keyPrefix"], _HEX32)
            or not _is_hex(parameters["nonce"], _HEX32)
            or not _is_hex(parameters["salt"], _HEX32)):
        raise _InvalidProof("invalid_parameters")

    expires_at = parameters["expiresAt"]
    if type(expires_at) is not int or not 0 < expires_at <= MAX_TIMESTAMP:
        raise _InvalidProof("invalid_parameters")
    if "data" in parameters:
        if parameters["data"] is None:
            raise _InvalidProof("invalid_parameters")
        try:
            _validated_context(parameters["data"])
        except ValueError:
            raise _InvalidProof("invalid_parameters") from None


def _validate_solution(solution, settings):
    required = {"counter", "derivedKey"}
    if type(solution) is not dict or not required <= solution.keys() <= required | {"time"}:
        raise _InvalidProof("invalid_payload")

    counter = solution["counter"]
    if (type(counter) is not int
            or not settings.counter_min <= counter <= settings.counter_max
            or not _is_hex(solution["derivedKey"], _HEX64)):
        raise _InvalidProof("invalid_solution")

    # The reported solve time is optional and untrusted.
    if "time" in solution:
        elapsed = solution["time"]
        if type(elapsed) not in (int, float) or not 0 <= elapsed <= MAX_TIMESTAMP:
            raise _InvalidProof("invalid_payload")


def _parse_payload(payload, settings):
    data = _decode_payload(payload)
    if type(data) is not dict or data.keys() != {"challenge", "solution"}:
        raise _InvalidProof("invalid_payload")

    challenge = data["challenge"]
    if (type(challenge) is not dict
            or not {"parameters"} <= challenge.keys() <= {"parameters", "signature"}):
        raise _InvalidProof("invalid_payload")
    if not _is_hex(challenge.get("signature"), _HEX64):
        raise _InvalidProof("invalid_signature")
    _validate_parameters(challenge["parameters"], settings)
    _validate_solution(data["solution"], settings)
    return altcha.Payload.from_dict(data)


class PowAdapter:
    """Create and verify proofs using the upstream cryptographic implementation."""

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

    def verify_solution(self, payload: str | bytes | None) -> ProofResult:
        """Authenticate and verify the proof, without consuming its challenge.

        Only verified proofs expose signed metadata and a stable identity.
        Unexpected upstream failures propagate rather than accepting a proof
        or misclassifying a broken verifier as an invalid consumer request.
        """
        try:
            parsed = _parse_payload(payload, self._settings)
        except _InvalidProof as error:
            return ProofResult(str(error))

        parameters = parsed.challenge.parameters
        expires_at = parameters.expires_at
        if expires_at <= time.time():
            return ProofResult("expired")

        # No fast-path key signature: upstream must check the derived key
        # AND that it matches the authenticated deterministic key prefix.
        result = altcha.verify_solution(
            parsed, self._settings.hmac_secret, counter_mode="uint32"
        )
        if result.expired:
            return ProofResult("expired")
        if result.invalid_signature:
            return ProofResult("invalid_signature")
        if not result.verified:
            return ProofResult("invalid_solution")
        if expires_at <= time.time():
            return ProofResult("expired")

        # The upstream signature authenticates the canonical challenge
        # parameters, independent of the surrounding payload representation.
        return ProofResult(
            "valid",
            challenge_id=parsed.challenge.signature,
            expires_at=expires_at,
            context=parameters.data,
        )
