"""Contract for the short-lived, shared replay evidence."""

from enum import Enum
from typing import Protocol


class ConsumeResult(str, Enum):
    CONSUMED = "consumed"
    ALREADY_USED = "already_used"
    EXPIRED = "expired"


class StorageError(RuntimeError):
    """Replay evidence could not be accessed or updated safely."""


class ReplayStorage(Protocol):
    """An atomic consume-if-absent operation over authenticated challenges."""

    def consume(self, challenge_id: str, expires_at: int) -> ConsumeResult:
        """Consume a challenge once or report that it was used or expired.

        The ID identifies the authenticated challenge, not the raw payload.
        Recheck expiration as part of the atomic operation. On success,
        retain evidence until the challenge can no longer be verified.
        Return CONSUMED only after the write is complete. Raise StorageError
        if the operation cannot be performed safely.
        """
        ...
