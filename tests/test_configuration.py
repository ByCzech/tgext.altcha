import unittest

from tgext.altcha.configuration import (
    ConfigurationError,
    MAX_COST,
    MAX_COUNTER,
    PBKDF2_ALGORITHMS,
    PowSettings,
    ReplaySettings,
)


class PowSettingsTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "altcha.hmac_secret": "test-secret-not-for-production",
            "altcha.cost": "20",
            "altcha.counter_min": "1",
            "altcha.counter_max": "8",
        }

    def test_tg2_config_strings_and_defaults(self):
        settings = PowSettings.from_config(self.config)
        self.assertEqual(settings.cost, 20)
        self.assertEqual(settings.counter_min, 1)
        self.assertEqual(settings.counter_max, 8)
        self.assertEqual(settings.challenge_ttl, 180)
        self.assertEqual(settings.algorithm, "PBKDF2/SHA-256")
        self.assertNotIn(settings.hmac_secret, repr(settings))

    def test_all_supported_algorithms(self):
        for algorithm in PBKDF2_ALGORITHMS:
            with self.subTest(algorithm=algorithm):
                self.config["altcha.algorithm"] = algorithm
                self.config["altcha.challenge_ttl"] = "90"
                settings = PowSettings.from_config(self.config)
                self.assertEqual(settings.algorithm, algorithm)
                self.assertEqual(settings.challenge_ttl, 90)

    def test_missing_required_values(self):
        for key in self.config:
            with self.subTest(key=key):
                config = self.config.copy()
                del config[key]
                with self.assertRaises(ConfigurationError):
                    PowSettings.from_config(config)

    def test_reject_invalid_config(self):
        cases = {
            "hmac_secret": [None, "", "   ", 123, b"secret", "\ud800"],
            "algorithm": [None, "SHA-256", "SCRYPT", "pbkdf2/sha-256", []],
            "cost": [False, 0, -1, 1.5, "1.5", "bad", MAX_COST + 1],
            "counter_min": [False, 0, 9, -1, MAX_COUNTER + 1],
            "counter_max": [False, 0, -1, MAX_COUNTER + 1],
            "challenge_ttl": [False, 0, -1, 1.5, MAX_COST + 1],
        }
        for name, values in cases.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    config = {**self.config, f"altcha.{name}": value}
                    with self.assertRaises(ConfigurationError):
                        PowSettings.from_config(config)

    def test_direct_construction_is_validated(self):
        with self.assertRaises(ConfigurationError):
            PowSettings("secret", True, 1, 8)
        with self.assertRaises(ConfigurationError):
            PowSettings("secret", 20, 9, 8)


class ReplaySettingsTests(unittest.TestCase):
    def test_default_cleanup_interval(self):
        settings = ReplaySettings.from_config({"altcha.storage_dir": "/run/myapp-altcha"})
        self.assertEqual(settings.data_dir, "/run/myapp-altcha")
        self.assertEqual(settings.cleanup_interval, 60)

    def test_configured_cleanup_interval(self):
        settings = ReplaySettings.from_config({
            "altcha.storage_dir": "/run/myapp-altcha",
            "altcha.storage_cleanup_interval": "15",
        })
        self.assertEqual(settings.cleanup_interval, 15)

    def test_invalid_settings(self):
        for directory in (None, "", "  ", 123, "invalid" + chr(0) + "path"):
            with self.subTest(directory=directory):
                with self.assertRaises(ConfigurationError):
                    ReplaySettings.from_config({"altcha.storage_dir": directory})

        for value in (0, -1, True, 1.5, "abc", MAX_COST + 1):
            with self.subTest(interval=value):
                with self.assertRaises(ConfigurationError):
                    ReplaySettings.from_config({
                        "altcha.storage_dir": "/run/myapp-altcha",
                        "altcha.storage_cleanup_interval": value,
                    })


if __name__ == "__main__":
    unittest.main()
