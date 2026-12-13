"""Short-lived replay evidence using Beaker's file namespace.

The directory and all its parents must be controlled by the application or
a trusted administrator. Beaker serializes data with pickle.
"""

from contextlib import contextmanager
import os
from pathlib import Path
import pickle
import re
import stat
import time

from beaker.container import FileNamespaceManager
from beaker.synchronization import FileSynchronizer, has_flock

from ..configuration import MAX_TIMESTAMP, ReplaySettings
from . import ConsumeResult, StorageError


_ID = re.compile(r"[0-9a-f]{64}")


def _valid_id(value):
    return type(value) is str and _ID.fullmatch(value) is not None


def _valid_expiry(value):
    return type(value) is int and 0 < value <= MAX_TIMESTAMP


def _private_directory(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077):
        raise StorageError("ALTCHA storage must be an application-owned private directory")


def _regular_file(path):
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise StorageError("ALTCHA storage contains a non-regular file")


def _validate_state(state):
    if (type(state) is not dict or state.keys() != {"version", "last_cleanup", "used"}
            or type(state["version"]) is not int or state["version"] != 1
            or type(state["last_cleanup"]) is not int
            or not 0 <= state["last_cleanup"] <= MAX_TIMESTAMP
            or type(state["used"]) is not dict):
        raise StorageError("Invalid ALTCHA replay evidence")
    if any(not _valid_id(key) or not _valid_expiry(expiry)
           for key, expiry in state["used"].items()):
        raise StorageError("Invalid ALTCHA replay entry")


class _ReplayNamespace(FileNamespaceManager):
    """Use Beaker locking/writes but never silently discard unreadable data."""

    allow_initialize = False

    def do_open(self, flags, replace):
        if replace:
            raise StorageError("ALTCHA replay evidence must not be replaced blindly")

        # Default to no write on release, even after acquiring an exclusive
        # lock. The caller opts in to the normal Beaker write only when ready.
        self.hash = {}
        self.flags = "r"
        self.missing = False
        try:
            _regular_file(self.file)
        except FileNotFoundError:
            if not self.allow_initialize:
                raise
            # A missing parent is a storage fault, not a new empty namespace.
            if not Path(self.file).parent.is_dir():
                raise
            self.missing = True
            return

        # Do not use FileNamespaceManager.do_open(), which can ignore EACCES
        # and ENOENT. Only a genuinely absent file at startup is initialized.
        with open(self.file, "rb") as stream:
            self.hash = pickle.load(stream)
            if stream.read(1):
                raise StorageError("Trailing data in ALTCHA replay evidence")
        _validate_state(self.hash)

    def mark_dirty(self):
        self.flags = "c"

    def do_close(self):
        try:
            # Beaker writes to a temporary file and atomically renames it.
            super().do_close()
        finally:
            # Beaker may otherwise retain modified data after a write failure.
            self.hash = {}
            self.flags = None


class BeakerFileStorage:
    """A local POSIX backend sharing one replay namespace across workers."""

    def __init__(self, settings: ReplaySettings):
        self._cleanup_interval = settings.cleanup_interval

        if os.name != "posix" or not has_flock:
            raise StorageError("ALTCHA Beaker storage requires shared POSIX file locks")
        try:
            root = Path(settings.data_dir)
            root.mkdir(mode=0o700, exist_ok=True)
            _private_directory(root)
            self._data_dir = root.resolve(strict=True)

            # Beaker caches synchronizers by namespace, not lock directory.
            # The canonical directory makes unrelated applications independent.
            namespace = "tgext.altcha.replay:" + str(self._data_dir)
            self._namespace = _ReplayNamespace(namespace, data_dir=str(self._data_dir))
            if not isinstance(self._namespace.access_lock, FileSynchronizer):
                raise StorageError("Beaker did not provide an interprocess file lock")

            self._namespace.allow_initialize = True
            try:
                with self._locked() as manager:
                    if manager.missing:
                        manager.hash = {
                            "version": 1,
                            "last_cleanup": int(time.time()),
                            "used": {},
                        }
                        _validate_state(manager.hash)
                        manager.mark_dirty()
            finally:
                self._namespace.allow_initialize = False
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("Cannot initialize ALTCHA replay storage") from error

    @contextmanager
    def _locked(self):
        try:
            if not self._namespace.acquire_write_lock():
                raise StorageError("Cannot lock ALTCHA replay storage")
            try:
                yield self._namespace
            finally:
                # Success is reported only after this completes, including
                # Beaker's write/rename and the release of the exclusive lock.
                self._namespace.release_write_lock()
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("ALTCHA replay storage operation failed") from error

    def consume(self, challenge_id: str, expires_at: int) -> ConsumeResult:
        if not _valid_id(challenge_id) or not _valid_expiry(expires_at):
            raise ValueError("Invalid authenticated challenge identity or expiration")

        try:
            _private_directory(self._data_dir)
            # Do not permit normal consumption to silently recreate a lost lock.
            _regular_file(self._namespace.access_lock.filename)
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("ALTCHA replay storage or its lock is missing") from error

        with self._locked() as manager:
            now = time.time()
            state = manager.hash
            last_cleanup = state["last_cleanup"]
            # All workers use the same local wall clock. A backward time step
            # across the last cleanup could otherwise revive deleted proofs.
            if now < last_cleanup:
                raise StorageError("Wall clock moved backwards across replay cleanup")
            if expires_at <= now:
                return ConsumeResult.EXPIRED

            used = state["used"]
            if challenge_id in used:
                return ConsumeResult.ALREADY_USED

            if now - last_cleanup >= self._cleanup_interval:
                state["used"] = {key: expiry for key, expiry in used.items() if expiry > now}
                state["last_cleanup"] = int(now)
                used = state["used"]

            used[challenge_id] = expires_at
            manager.mark_dirty()

        # The proof may have expired during a slow atomic write. It remains
        # consumed, but cannot be reported as a successful validation.
        if expires_at <= time.time():
            return ConsumeResult.EXPIRED
        return ConsumeResult.CONSUMED
