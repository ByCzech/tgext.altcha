import base64
from concurrent.futures import ThreadPoolExecutor
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import altcha

from tgext.altcha.configuration import PowSettings, ReplaySettings
from tgext.altcha.service import AltchaService
from tgext.altcha.storage import ConsumeResult, ReplayStorage, StorageError
from tgext.altcha.storage.beaker import BeakerFileStorage


SECRET = "service-test-secret-not-for-production"


def _solve(challenge):
    upstream = altcha.Challenge.from_dict(challenge)
    return altcha.Payload(upstream, altcha.solve_challenge(upstream)).to_base64()


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = PowSettings(SECRET, 20, 2, 8)
        self.storage = Mock(spec=ReplayStorage)
        self.storage.consume.return_value = ConsumeResult.CONSUMED
        self.service = AltchaService(self.settings, self.storage)

    def test_generation_has_no_storage_access(self):
        challenge = self.service.create_challenge()
        self.assertIn("signature", challenge)
        self.storage.consume.assert_not_called()

    def test_invalid_payload_has_no_storage_access(self):
        result = self.service.verify_solution("bad!")
        self.assertFalse(result.verified)
        self.assertFalse(result)
        self.assertEqual(result.reason, "invalid_payload")
        self.assertIsNone(result.context)
        self.storage.consume.assert_not_called()

    def test_consumption_uses_authenticated_identity_and_expiry(self):
        context = {"purpose": "registration"}
        challenge = self.service.create_challenge(context)
        result = self.service.verify_solution(_solve(challenge), context)
        self.assertTrue(result.verified and result)
        self.assertEqual(result.reason, "valid")
        self.assertEqual(result.context, context)
        self.storage.consume.assert_called_once_with(
            challenge["signature"], challenge["parameters"]["expiresAt"]
        )

    def test_context_mismatch_is_not_consumed(self):
        context = {"purpose": "registration", "tenant": 2}
        payload = _solve(self.service.create_challenge(context))
        for expected in ({"purpose": "another", "tenant": 2},
                         {"purpose": "registration"}, {}):
            with self.subTest(expected=expected):
                result = self.service.verify_solution(payload, expected)
                self.assertFalse(result.verified)
                self.assertEqual(result.reason, "context_mismatch")
                self.assertEqual(result.context, context)
                self.storage.consume.assert_not_called()
        self.assertTrue(self.service.verify_solution(payload, context).verified)

    def test_context_boolean_is_distinct_from_number(self):
        payload = _solve(self.service.create_challenge({"flag": True, "n": 2.0}))
        result = self.service.verify_solution(payload, {"flag": 1, "n": 2})
        self.assertEqual(result.reason, "context_mismatch")
        self.storage.consume.assert_not_called()
        self.assertTrue(self.service.verify_solution(
            payload, {"flag": True, "n": 2}).verified)

    def test_none_has_no_context_requirement(self):
        payload = _solve(self.service.create_challenge({"purpose": "registration"}))
        result = self.service.verify_solution(payload)
        self.assertTrue(result.verified)
        self.assertEqual(result.context, {"purpose": "registration"})

    def test_empty_context_is_distinct_from_absent_context(self):
        payload = _solve(self.service.create_challenge())
        self.assertEqual(self.service.verify_solution(payload, {}).reason, "context_mismatch")
        self.storage.consume.assert_not_called()
        self.assertTrue(self.service.verify_solution(
            _solve(self.service.create_challenge({})), {}).verified)

    def test_tampered_context_is_never_exposed_as_authenticated(self):
        payload = _solve(self.service.create_challenge({"purpose": "registration"}))
        data = json.loads(base64.b64decode(payload))
        data["challenge"]["parameters"]["data"]["purpose"] = "different"
        result = self.service.verify_solution(base64.b64encode(json.dumps(data).encode()))
        self.assertEqual(result.reason, "invalid_signature")
        self.assertIsNone(result.context)
        self.storage.consume.assert_not_called()

    def test_invalid_expected_context_is_a_consumer_error(self):
        payload = _solve(self.service.create_challenge())
        with self.assertRaises(ValueError):
            self.service.verify_solution(payload, {"purpose": []})
        self.storage.consume.assert_not_called()

    def test_storage_rejection_and_failure_results(self):
        payload = _solve(self.service.create_challenge({"purpose": "registration"}))
        for status, reason in (
                (ConsumeResult.ALREADY_USED, "already_used"),
                (ConsumeResult.EXPIRED, "expired"),
                (None, "storage_error"),
                (True, "storage_error")):
            self.storage.consume.return_value = status
            result = self.service.verify_solution(payload)
            self.assertFalse(result.verified or result)
            self.assertEqual(result.reason, reason)
            self.assertEqual(result.context, {"purpose": "registration"})
        self.storage.consume.side_effect = StorageError("test storage failure")
        self.assertEqual(self.service.verify_solution(payload).reason, "storage_error")

    def test_real_storage_with_alternate_payload_representation(self):
        with TemporaryDirectory() as directory:
            storage = BeakerFileStorage(ReplaySettings(directory))
            service = AltchaService(self.settings, storage)
            context = {"purpose": "registration"}
            payload = _solve(service.create_challenge(context))
            self.assertEqual(service.verify_solution(payload, {}).reason, "context_mismatch")
            self.assertTrue(service.verify_solution(payload, context).verified)
            data = json.loads(base64.b64decode(payload))
            data["solution"]["time"] = 42
            alternate = base64.b64encode(json.dumps(data, sort_keys=True, indent=1).encode())
            self.assertEqual(service.verify_solution(alternate).reason, "already_used")
            another = AltchaService(self.settings, BeakerFileStorage(ReplaySettings(directory)))
            self.assertEqual(another.verify_solution(payload).reason, "already_used")

    def test_real_storage_concurrent_solved_proofs(self):
        with TemporaryDirectory() as directory:
            service = AltchaService(self.settings, BeakerFileStorage(ReplaySettings(directory)))
            payload = _solve(service.create_challenge())
            with ThreadPoolExecutor(max_workers=8) as pool:
                reasons = list(pool.map(lambda _: service.verify_solution(payload).reason,
                                        range(64)))
            self.assertEqual(reasons.count("valid"), 1)
            self.assertEqual(reasons.count("already_used"), 63)


if __name__ == "__main__":
    unittest.main()
