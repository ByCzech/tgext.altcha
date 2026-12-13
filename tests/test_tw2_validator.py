import importlib.util
import unittest
from unittest.mock import patch

from tgext.altcha.configuration import ConfigurationError
from tgext.altcha.service import VerificationResult


HAS_TW2 = (importlib.util.find_spec("tw2") is not None and
           importlib.util.find_spec("tw2.core") is not None)
if HAS_TW2:
    import tw2.core as twc
    from tgext.altcha.validators import AltchaValidator


@unittest.skipUnless(HAS_TW2, "TW2 optional dependencies are not installed")
class AltchaValidatorTests(unittest.TestCase):
    def test_valid_proof_is_consumed_and_omitted(self):
        context = {"purpose": "registration"}
        validator = AltchaValidator(expected_context=context)
        with patch("tgext.altcha.validators.verify_solution",
                   return_value=VerificationResult("valid", context)) as verify:
            self.assertIs(validator.to_python("payload"), twc.EmptyField)
            verify.assert_called_once_with("payload", expected_context=context)
        self.assertEqual(validator.from_python("old-payload"), "")

    def test_missing_proof_is_required(self):
        validator = AltchaValidator()
        for payload in (None, "", []):
            with self.subTest(payload=payload):
                with patch("tgext.altcha.validators.verify_solution") as verify:
                    with self.assertRaises(twc.ValidationError):
                        validator.to_python(payload)
                    verify.assert_not_called()

    def test_errors_are_user_facing_and_do_not_leak_diagnostics(self):
        for reason, key in (
            ("invalid_payload", "failed"), ("invalid_signature", "failed"),
            ("context_mismatch", "failed"), ("expired", "expired"),
            ("already_used", "already been used"), ("storage_error", "unavailable"),
        ):
            with self.subTest(reason=reason):
                with patch("tgext.altcha.validators.verify_solution",
                           return_value=VerificationResult(reason)):
                    with self.assertRaisesRegex(twc.ValidationError, key):
                        AltchaValidator().to_python("payload")

    def test_unconfigured_service_fails_closed(self):
        with patch("tgext.altcha.validators.verify_solution",
                   side_effect=ConfigurationError("internal information")):
            with self.assertRaisesRegex(twc.ValidationError, "unavailable"):
                AltchaValidator().to_python("payload")


if __name__ == "__main__":
    unittest.main()
