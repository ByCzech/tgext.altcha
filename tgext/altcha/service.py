"""The application service: validate proofs and atomically consume challenges."""

from dataclasses import dataclass, field

from .configuration import PowSettings
from .pow import PowAdapter, _validated_context
from .storage import ConsumeResult, ReplayStorage, StorageError


@dataclass(frozen=True)
class VerificationResult:
    """Result of validation, including replay protection.

    Context, when present, has been cryptographically authenticated. A
    successful result means the proof has been consumed, not merely solved.
    """

    reason: str
    context: dict | None = field(default=None, repr=False)

    @property
    def verified(self) -> bool:
        return self.reason == "valid"

    def __bool__(self) -> bool:
        return self.verified


def _context_matches(expected, actual):
    if actual is None or expected.keys() != actual.keys():
        return False
    # JSON numbers have one numeric type: 1 and 1.0 are equivalent.
    # In Python, however, True == 1 and False == 0, which must not match.
    return all(
        (type(value) is bool) == (type(actual[key]) is bool) and value == actual[key]
        for key, value in expected.items()
    )


class AltchaService:
    """One service per application, with a shared atomic replay backend."""

    def __init__(self, settings: PowSettings, storage: ReplayStorage):
        self._pow = PowAdapter(settings)
        self._storage = storage

    def create_challenge(self, context=None) -> dict:
        """Issue a challenge without reading or writing replay evidence."""
        return self._pow.create_challenge(context=context)

    def verify_solution(self, payload, expected_context=None) -> VerificationResult:
        """Verify a proof and consume it atomically on success.

        Expected context is supplied by trusted application logic, never by
        the submitted proof. None means no context requirement; a dictionary
        requires an exact match of the signed fields and JSON scalar values.
        A context mismatch does not consume the challenge.
        """
        expected = _validated_context(expected_context)
        proof = self._pow.verify_solution(payload)
        if not proof.verified:
            return VerificationResult(proof.reason)

        context = proof.context
        if expected is not None and not _context_matches(expected, context):
            return VerificationResult("context_mismatch", context)

        try:
            consumed = self._storage.consume(proof.challenge_id, proof.expires_at)
        except StorageError:
            return VerificationResult("storage_error", context)

        if consumed is ConsumeResult.CONSUMED:
            return VerificationResult("valid", context)
        if consumed is ConsumeResult.ALREADY_USED:
            return VerificationResult("already_used", context)
        if consumed is ConsumeResult.EXPIRED:
            return VerificationResult("expired", context)
        # A broken backend must never accidentally accept a proof.
        return VerificationResult("storage_error", context)
