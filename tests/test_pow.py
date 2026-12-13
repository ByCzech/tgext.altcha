import unittest
from unittest.mock import patch

import altcha

from tgext.altcha.configuration import MAX_CONTEXT_BYTES, MAX_TIMESTAMP, PBKDF2_ALGORITHMS, PowSettings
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


if __name__ == "__main__":
    unittest.main()
