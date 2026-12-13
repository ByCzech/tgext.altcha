import base64
from copy import deepcopy
import json
import struct
import time
import unittest
from unittest.mock import patch

import altcha

from tgext.altcha.configuration import (
    MAX_CONTEXT_BYTES, MAX_PAYLOAD_BYTES, MAX_TIMESTAMP, PBKDF2_ALGORITHMS, PowSettings,
)
from tgext.altcha.pow import PowAdapter


SECRET = "test-secret-not-for-production"


def make_adapter(algorithm="PBKDF2/SHA-256", **kwargs):
    return PowAdapter(PowSettings(
        hmac_secret=SECRET,
        cost=20,
        counter_min=2,
        counter_max=8,
        algorithm=algorithm,
        **kwargs,
    ))


class ChallengeTests(unittest.TestCase):
    def test_create_and_solve_all_algorithms(self):
        for algorithm in PBKDF2_ALGORITHMS:
            with self.subTest(algorithm=algorithm):
                adapter = make_adapter(algorithm)
                challenge = adapter.create_challenge()
                parameters = challenge["parameters"]
                self.assertEqual(parameters["algorithm"], algorithm)
                self.assertEqual(parameters["cost"], 20)
                self.assertEqual(parameters["keyLength"], 32)
                self.assertEqual(len(parameters["keyPrefix"]), 32)
                self.assertEqual(len(parameters["nonce"]), 32)
                self.assertEqual(len(parameters["salt"]), 32)
                self.assertEqual(len(challenge["signature"]), 64)
                self.assertNotIn("keySignature", parameters)
                self.assertNotIn("data", parameters)
                upstream_challenge = altcha.Challenge.from_dict(challenge)
                solution = altcha.solve_challenge(upstream_challenge)
                self.assertIsNotNone(solution)
                self.assertLessEqual(2, solution.counter)
                self.assertLessEqual(solution.counter, 8)
                self.assertTrue(altcha.verify_solution(
                    altcha.Payload(upstream_challenge, solution), SECRET
                ).verified)

    def test_expiration_and_context(self):
        adapter = make_adapter(challenge_ttl=60)
        context = {"purpose": "registration", "tenant": 17, "flag": True, "empty": None}
        with patch("tgext.altcha.pow.time.time", return_value=1000.75):
            challenge = adapter.create_challenge(context)
        self.assertEqual(challenge["parameters"]["expiresAt"], 1060)
        self.assertEqual(challenge["parameters"]["data"], context)
        context["tenant"] = 42
        self.assertEqual(challenge["parameters"]["data"]["tenant"], 17)

    def test_fresh_nonces_and_salts(self):
        adapter = make_adapter()
        a, b = (adapter.create_challenge()["parameters"] for _ in range(2))
        self.assertNotEqual(a["nonce"], b["nonce"])
        self.assertNotEqual(a["salt"], b["salt"])

    def test_counter_inclusive_range(self):
        adapter = make_adapter()
        for offset, expected in ((0, 2), (6, 8)):
            with self.subTest(offset=offset):
                with patch("tgext.altcha.pow.secrets.randbelow", return_value=offset) as rand:
                    challenge = adapter.create_challenge()
                rand.assert_called_once_with(7)
                solution = altcha.solve_challenge(altcha.Challenge.from_dict(challenge))
                self.assertEqual(solution.counter, expected)

    def test_invalid_context_is_rejected_before_generation(self):
        adapter = make_adapter()
        invalid = [
            [], {"__proto__": "x"}, {1: "x"}, {"key": []}, {"key": {}},
            {"purpose": "registrace č"}, {"č": "value"}, {"n": float("nan")},
            {"n": float("inf")}, {"n": MAX_TIMESTAMP + 1},
            {"s": "x" * MAX_CONTEXT_BYTES},
        ]
        for value in invalid:
            with self.subTest(context=value):
                with patch("tgext.altcha.pow.altcha.create_challenge") as upstream:
                    with self.assertRaises(ValueError):
                        adapter.create_challenge(value)
                    upstream.assert_not_called()


def encode(data, **kwargs):
    return base64.b64encode(json.dumps(data, **kwargs).encode("utf-8")).decode("ascii")


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.adapter = make_adapter()
        self.challenge = self.adapter.create_challenge({"purpose": "registration"})
        challenge = altcha.Challenge.from_dict(self.challenge)
        self.solution = altcha.solve_challenge(challenge)
        self.data = altcha.Payload(challenge, self.solution).to_dict()

    def assert_rejected(self, payload, reason):
        result = self.adapter.verify_solution(payload)
        self.assertFalse(result.verified)
        self.assertEqual(result.reason, reason)
        self.assertIsNone(result.challenge_id)
        self.assertIsNone(result.expires_at)
        self.assertIsNone(result.context)

    def test_verify_all_pbkdf2_algorithms(self):
        for algorithm in PBKDF2_ALGORITHMS:
            with self.subTest(algorithm=algorithm):
                adapter = make_adapter(algorithm)
                challenge = altcha.Challenge.from_dict(adapter.create_challenge({"id": 4}))
                solution = altcha.solve_challenge(challenge)
                result = adapter.verify_solution(altcha.Payload(challenge, solution).to_base64())
                self.assertTrue(result.verified)
                self.assertEqual(result.reason, "valid")
                self.assertEqual(result.challenge_id, challenge.signature)
                self.assertEqual(result.expires_at, challenge.parameters.expires_at)
                self.assertEqual(result.context, {"id": 4})

    def test_representation_independent_challenge_identity(self):
        a = self.adapter.verify_solution(encode(self.data))
        reordered = deepcopy(self.data)
        reordered["solution"]["time"] = 42
        b = self.adapter.verify_solution(encode(reordered, sort_keys=True, indent=1))
        self.assertTrue(a.verified and b.verified)
        self.assertEqual(a.challenge_id, b.challenge_id)

    def test_missing_and_malformed_wire_payloads(self):
        for value in (None, "", b""):
            with self.subTest(value=value):
                self.assert_rejected(value, "missing_payload")
        bad_values = (
            "!", "YWJj====?", "A" * (MAX_PAYLOAD_BYTES + 1), "č", 42,
            base64.b64encode(bytes([255])), base64.b64encode(b"{bad json"),
            base64.b64encode(b'{"a":1,"a":2}'),
            base64.b64encode(b"[" * 1200 + b"]" * 1200),
            base64.b64encode(b'{"a":NaN}'),
            encode(None), encode([]), encode({}), encode({"test": True}),
        )
        for value in bad_values:
            with self.subTest(value=str(value)[:40]):
                with patch("tgext.altcha.pow.altcha.verify_solution") as upstream:
                    self.assert_rejected(value, "invalid_payload")
                    upstream.assert_not_called()

    def test_duplicate_signed_members_are_rejected(self):
        text = json.dumps(self.data).replace('"cost": 20', '"cost": 1, "cost": 20')
        self.assertNotEqual(text, json.dumps(self.data))
        self.assert_rejected(base64.b64encode(text.encode()), "invalid_payload")

    def test_missing_invalid_or_wrong_signature(self):
        for signature in (None, "", 42, "z" * 64, "0" * 64):
            with self.subTest(signature=signature):
                data = deepcopy(self.data)
                if signature is None:
                    del data["challenge"]["signature"]
                else:
                    data["challenge"]["signature"] = signature
                self.assert_rejected(encode(data), "invalid_signature")

    def test_expiration_boundary(self):
        expiry = self.challenge["parameters"]["expiresAt"]
        with patch("tgext.altcha.pow.time.time", return_value=expiry - 0.1):
            self.assertTrue(self.adapter.verify_solution(encode(self.data)).verified)
        with patch("tgext.altcha.pow.time.time", return_value=expiry):
            self.assert_rejected(encode(self.data), "expired")
        with patch("tgext.altcha.pow.time.time", return_value=expiry + 1):
            self.assert_rejected(encode(self.data), "expired")

    def test_expiration_during_verification(self):
        expiry = self.challenge["parameters"]["expiresAt"]
        upstream_result = altcha.verify_solution(
            altcha.Payload.from_dict(self.data), SECRET
        )
        with patch("tgext.altcha.pow.time.time", side_effect=[expiry - 0.1, expiry]):
            with patch("tgext.altcha.pow.altcha.verify_solution", return_value=upstream_result):
                self.assert_rejected(encode(self.data), "expired")

    def test_tampered_signed_expiration_and_context(self):
        for key, value in (
            ("expiresAt", self.challenge["parameters"]["expiresAt"] + 60),
            ("data", {"purpose": "different"}),
            ("salt", "0" * 32),
            ("nonce", "1" * 32),
            ("keyPrefix", "2" * 32),
        ):
            with self.subTest(key=key):
                data = deepcopy(self.data)
                data["challenge"]["parameters"][key] = value
                self.assert_rejected(encode(data), "invalid_signature")

    def test_signed_challenges_with_unsafe_prefix_or_missing_expiry(self):
        for options in (
            {"key_prefix_length": 0}, {"key_prefix_length": 32}, {"expires_at": None},
        ):
            with self.subTest(options=options):
                kwargs = {"expires_at": int(time.time()) + 180, **options}
                challenge = altcha.create_challenge(
                    "PBKDF2/SHA-256", 20, counter=5, hmac_secret=SECRET, **kwargs
                )
                data = {"challenge": challenge.to_dict(), "solution": self.solution.to_dict()}
                with patch("tgext.altcha.pow.altcha.verify_solution") as upstream:
                    self.assert_rejected(encode(data), "invalid_parameters")
                    upstream.assert_not_called()

    def test_disallowed_parameters_rejected_before_upstream(self):
        cases = (
            ("algorithm", "SHA-256", "unsupported_algorithm"),
            ("algorithm", "PBKDF2/SHA-512", "unsupported_algorithm"),
            ("cost", 1, "invalid_parameters"),
            ("cost", True, "invalid_parameters"),
            ("cost", 10**15, "invalid_parameters"),
            ("keyLength", 1, "invalid_parameters"),
            ("keyLength", 32.0, "invalid_parameters"),
            ("keyPrefix", "", "invalid_parameters"),
            ("keyPrefix", "0" * 64, "invalid_parameters"),
            ("nonce", "?", "invalid_parameters"),
            ("expiresAt", False, "invalid_parameters"),
            ("expiresAt", 0, "invalid_parameters"),
            ("expiresAt", None, "invalid_parameters"),
            ("expiresAt", MAX_TIMESTAMP + 1, "invalid_parameters"),
            ("data", None, "invalid_parameters"),
            ("data", {"__proto__": "x"}, "invalid_parameters"),
            ("data", {"nested": {"key": "value"}}, "invalid_parameters"),
            ("data", {"str": "č"}, "invalid_parameters"),
            ("keySignature", "0" * 64, "invalid_parameters"),
        )
        for key, value, reason in cases:
            with self.subTest(key=key, value=value):
                data = deepcopy(self.data)
                data["challenge"]["parameters"][key] = value
                with patch("tgext.altcha.pow.altcha.verify_solution") as upstream:
                    self.assert_rejected(encode(data), reason)
                    upstream.assert_not_called()

    def test_wrong_counter_and_derived_key(self):
        for key, value in (
            ("counter", True), ("counter", 4.0), ("counter", 1),
            ("counter", 9), ("derivedKey", "gg"), ("derivedKey", "0" * 64),
        ):
            with self.subTest(key=key, value=value):
                data = deepcopy(self.data)
                data["solution"][key] = value
                self.assert_rejected(encode(data), "invalid_solution")

    def test_reject_correct_key_for_wrong_counter(self):
        # GHSA-rx38-p542-v527 regression: the upstream verifier must enforce
        # the signed prefix even when the submitted key matches its counter.
        challenge = altcha.Challenge.from_dict(self.challenge)
        parameters = challenge.parameters
        counter = 2 if self.solution.counter != 2 else 3
        derived_key = altcha.derive_key_pbkdf2(
            parameters, bytes.fromhex(parameters.salt),
            bytes.fromhex(parameters.nonce) + struct.pack(">I", counter),
        ).hex()
        self.assertFalse(derived_key.startswith(parameters.key_prefix))
        bad_solution = altcha.Solution(counter=counter, derived_key=derived_key)
        self.assert_rejected(altcha.Payload(challenge, bad_solution).to_base64(),
                             "invalid_solution")

    def test_unexpected_upstream_failure_is_not_success(self):
        with patch("tgext.altcha.pow.altcha.verify_solution", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.adapter.verify_solution(encode(self.data))


if __name__ == "__main__":
    unittest.main()
