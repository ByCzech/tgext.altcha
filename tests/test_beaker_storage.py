import concurrent.futures
import multiprocessing
import os
from pathlib import Path
import pickle
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from tgext.altcha.configuration import ReplaySettings
from tgext.altcha.storage import ConsumeResult, StorageError
from tgext.altcha.storage.beaker import BeakerFileStorage


A = "a" * 64
B = "b" * 64
C = "c" * 64
D = "d" * 64


def _process_consume(directory, challenge_id, expiry):
    storage = BeakerFileStorage(ReplaySettings(directory))
    return storage.consume(challenge_id, expiry)


def _inherited_consume(storage, expiry, queue):
    queue.put(storage.consume(A, expiry))


def _interrupted_write(directory, expiry):
    storage = BeakerFileStorage(ReplaySettings(directory))
    # Beaker has already written and closed its temporary file at rename.
    # Simulate a terminating worker before the atomic replace.
    with patch("beaker.util.os.rename", side_effect=lambda *_args: os._exit(17)):
        storage.consume(B, expiry)


class BeakerStorageTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.settings = ReplaySettings(self.directory.name)
        self.storage = BeakerFileStorage(self.settings)
        self.file = Path(self.storage._namespace.file)
        self.lock_file = Path(self.storage._namespace.access_lock.filename)
        self.expiry = int(time.time()) + 120

    def read_state(self):
        with self.file.open("rb") as stream:
            return pickle.load(stream)

    def test_first_use_and_shared_replay_evidence(self):
        self.assertEqual(self.storage.consume(A, self.expiry), ConsumeResult.CONSUMED)
        another = BeakerFileStorage(self.settings)
        self.assertEqual(another.consume(A, self.expiry), ConsumeResult.ALREADY_USED)
        self.assertEqual(self.read_state()["used"], {A: self.expiry})
        self.assertEqual(another.consume(B, self.expiry), ConsumeResult.CONSUMED)
        self.assertEqual(self.storage.consume(B, self.expiry), ConsumeResult.ALREADY_USED)

    def test_independent_application_namespaces(self):
        with TemporaryDirectory() as other:
            storage = BeakerFileStorage(ReplaySettings(other))
            self.assertIsNot(storage._namespace.access_lock, self.storage._namespace.access_lock)
            self.assertEqual(storage.consume(A, self.expiry), ConsumeResult.CONSUMED)
            self.assertEqual(self.storage.consume(A, self.expiry), ConsumeResult.CONSUMED)

    def test_same_directory_canonical_namespace(self):
        other = BeakerFileStorage(ReplaySettings(self.directory.name + "/."))
        self.assertIs(self.storage._namespace.access_lock, other._namespace.access_lock)
        self.assertEqual(other._namespace.file, self.storage._namespace.file)

    def test_threaded_consume(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(
                lambda _: self.storage.consume(A, self.expiry), range(64)
            ))
        self.assertEqual(results.count(ConsumeResult.CONSUMED), 1)
        self.assertEqual(results.count(ConsumeResult.ALREADY_USED), 63)

    def test_multiprocess_consume(self):
        with concurrent.futures.ProcessPoolExecutor(
                max_workers=8, mp_context=multiprocessing.get_context("fork")) as pool:
            futures = [pool.submit(_process_consume, self.directory.name, A, self.expiry)
                       for _ in range(64)]
            results = [future.result(timeout=10) for future in futures]
        self.assertEqual(results.count(ConsumeResult.CONSUMED), 1)
        self.assertEqual(results.count(ConsumeResult.ALREADY_USED), 63)

    def test_prefork_storage_is_shared_across_workers(self):
        context = multiprocessing.get_context("fork")
        queue = context.Queue()
        self.addCleanup(queue.close)
        processes = [context.Process(target=_inherited_consume,
                                     args=(self.storage, self.expiry, queue))
                     for _ in range(8)]
        try:
            for process in processes:
                process.start()
            results = [queue.get(timeout=10) for _ in processes]
            for process in processes:
                process.join(timeout=10)
                self.assertEqual(process.exitcode, 0)
            self.assertEqual(results.count(ConsumeResult.CONSUMED), 1)
            self.assertEqual(results.count(ConsumeResult.ALREADY_USED), 7)
        finally:
            for process in processes:
                if process.is_alive():
                    process.kill()
                    process.join()

    def test_expiration_is_rechecked_after_waiting_for_lock(self):
        manager = self.storage._namespace
        acquire = manager.acquire_write_lock
        attempted = Event()

        def notify_then_acquire():
            attempted.set()
            return acquire()

        self.assertTrue(acquire())
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            with patch.object(manager, "acquire_write_lock", side_effect=notify_then_acquire):
                future = pool.submit(self.storage.consume, A, self.expiry)
                try:
                    self.assertTrue(attempted.wait(timeout=5))
                    with patch("tgext.altcha.storage.beaker.time.time", return_value=self.expiry):
                        manager.release_write_lock()
                        self.assertEqual(future.result(timeout=5), ConsumeResult.EXPIRED)
                finally:
                    if manager.openers and manager.access_lock.state.writing:
                        manager.release_write_lock()
        self.assertEqual(self.read_state()["used"], {})

    def test_expiry_boundary_does_not_write(self):
        before = self.file.read_bytes()
        with patch("tgext.altcha.storage.beaker.time.time", return_value=self.expiry):
            self.assertEqual(self.storage.consume(A, self.expiry), ConsumeResult.EXPIRED)
        self.assertEqual(before, self.file.read_bytes())

    def test_expiry_during_write_is_not_success(self):
        with patch("tgext.altcha.storage.beaker.time.time",
                   side_effect=[self.expiry - 0.1, self.expiry]):
            self.assertEqual(self.storage.consume(A, self.expiry), ConsumeResult.EXPIRED)
        self.assertEqual(self.read_state()["used"], {A: self.expiry})

    def test_opportunistic_cleanup_and_clock_rollback(self):
        with TemporaryDirectory() as directory:
            with patch("tgext.altcha.storage.beaker.time.time", return_value=1000):
                storage = BeakerFileStorage(ReplaySettings(directory, 60))
                self.assertEqual(storage.consume(A, 1020), ConsumeResult.CONSUMED)
                self.assertEqual(storage.consume(B, 1100), ConsumeResult.CONSUMED)
            with patch("tgext.altcha.storage.beaker.time.time", return_value=1021):
                self.assertEqual(storage.consume(C, 1100), ConsumeResult.CONSUMED)
                with open(storage._namespace.file, "rb") as stream:
                    self.assertIn(A, pickle.load(stream)["used"])
            with patch("tgext.altcha.storage.beaker.time.time", return_value=1060):
                self.assertEqual(storage.consume(D, 1100), ConsumeResult.CONSUMED)
                self.assertEqual(storage.consume(A, 1020), ConsumeResult.EXPIRED)
                with open(storage._namespace.file, "rb") as stream:
                    state = pickle.load(stream)
                self.assertEqual(state["last_cleanup"], 1060)
                self.assertEqual(set(state["used"]), {B, C, D})
            with patch("tgext.altcha.storage.beaker.time.time", return_value=1019):
                with self.assertRaises(StorageError):
                    storage.consume(A, 1020)

    def test_invalid_parameters_are_not_stored(self):
        for identity, expiry in (("", self.expiry), ("X" * 64, self.expiry), (A, True), (A, 0)):
            with self.subTest(identity=identity, expiry=expiry):
                with self.assertRaises(ValueError):
                    self.storage.consume(identity, expiry)
        self.assertEqual(self.read_state()["used"], {})

    def test_read_failure_does_not_discard_evidence(self):
        self.storage.consume(A, self.expiry)
        before = self.file.read_bytes()
        with patch("tgext.altcha.storage.beaker.open", create=True,
                   side_effect=PermissionError("test error")):
            with self.assertRaises(StorageError):
                self.storage.consume(B, self.expiry)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(self.storage.consume(A, self.expiry), ConsumeResult.ALREADY_USED)

    def test_corrupt_evidence_is_not_reinitialized(self):
        for broken in (b"not a pickle", pickle.dumps({}), pickle.dumps({
                "version": 1, "last_cleanup": 0, "used": {"invalid": 123}})):
            with self.subTest(broken=broken):
                self.file.write_bytes(broken)
                with self.assertRaises(StorageError):
                    self.storage.consume(A, self.expiry)
                with self.assertRaises(StorageError):
                    BeakerFileStorage(self.settings)
                self.assertEqual(self.file.read_bytes(), broken)

    def test_missing_evidence_during_runtime_is_an_error(self):
        self.storage.consume(A, self.expiry)
        self.file.unlink()
        with self.assertRaises(StorageError):
            self.storage.consume(A, self.expiry)
        self.assertFalse(self.file.exists())

    def test_missing_lock_during_runtime_is_an_error(self):
        self.lock_file.unlink()
        with self.assertRaises(StorageError):
            self.storage.consume(A, self.expiry)
        self.assertFalse(self.lock_file.exists())

    def test_write_failure_does_not_poison_next_operation(self):
        self.storage.consume(A, self.expiry)
        before = self.file.read_bytes()
        with patch("beaker.util.safe_write", side_effect=OSError("test write failure")):
            with self.assertRaises(StorageError):
                self.storage.consume(B, self.expiry)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(self.storage.consume(A, self.expiry), ConsumeResult.ALREADY_USED)
        self.assertEqual(self.storage.consume(B, self.expiry), ConsumeResult.CONSUMED)

    def test_lock_failure_is_not_success(self):
        before = self.file.read_bytes()
        with patch.object(self.storage._namespace, "acquire_write_lock",
                          side_effect=OSError("test lock failure")):
            with self.assertRaises(StorageError):
                self.storage.consume(A, self.expiry)
        self.assertEqual(self.file.read_bytes(), before)

    def test_release_failure_after_write_does_not_resurrect_proof(self):
        original = self.storage._namespace.release_write_lock

        def fail_after_release():
            original()
            raise OSError("test failure after writing")

        with patch.object(self.storage._namespace, "release_write_lock",
                          side_effect=fail_after_release):
            with self.assertRaises(StorageError):
                self.storage.consume(A, self.expiry)
        self.assertEqual(self.storage.consume(A, self.expiry), ConsumeResult.ALREADY_USED)

    def test_interrupted_worker_before_rename_preserves_previous_evidence(self):
        self.storage.consume(A, self.expiry)
        process = multiprocessing.get_context("fork").Process(
            target=_interrupted_write, args=(self.directory.name, self.expiry)
        )
        process.start()
        try:
            process.join(timeout=10)
            self.assertEqual(process.exitcode, 17)
        finally:
            if process.is_alive():
                process.kill()
                process.join()
        self.assertEqual(self.storage.consume(A, self.expiry), ConsumeResult.ALREADY_USED)
        self.assertEqual(self.storage.consume(B, self.expiry), ConsumeResult.CONSUMED)

    def test_private_directory_and_no_mutex_fallback(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "storage"
            storage = BeakerFileStorage(ReplaySettings(str(path)))
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)
            path.chmod(0o755)
            with self.assertRaises(StorageError):
                storage.consume(A, self.expiry)
            with self.assertRaises(StorageError):
                BeakerFileStorage(ReplaySettings(str(path)))
            path.chmod(0o700)
        with patch("tgext.altcha.storage.beaker.has_flock", False):
            with self.assertRaises(StorageError):
                BeakerFileStorage(self.settings)


if __name__ == "__main__":
    unittest.main()
