"""Settings for the deterministic PoW v2 adapter."""

from dataclasses import dataclass, field

from tg.support.converters import asint


PBKDF2_ALGORITHMS = (
    "PBKDF2/SHA-256",
    "PBKDF2/SHA-384",
    "PBKDF2/SHA-512",
)
MAX_COUNTER = 2**32 - 1
# PBKDF2 iteration counts are limited by the underlying signed C int.
MAX_COST = 2**31 - 1
MAX_TIMESTAMP = 2**53 - 1  # JavaScript's maximum safe integer
DEFAULT_COST = 1000
DEFAULT_COUNTER_MIN = 1000
DEFAULT_COUNTER_MAX = 4000
DEFAULT_CHALLENGE_TTL = 180

# Bound the wire payload (before decoding) and signed application metadata.
# These are safety limits, not difficulty settings.
MAX_PAYLOAD_BYTES = 8192
MAX_CONTEXT_BYTES = 1024


class ConfigurationError(ValueError):
    """The ALTCHA configuration is missing or invalid."""


def _require_integer(name, value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ConfigurationError(f"altcha.{name} must be an integer in [{minimum}, {maximum}]")


def _config_integer(config, name, default=None):
    key = f"altcha.{name}"
    value = config.get(key, default)
    # Do not let int() silently turn booleans or floats into configuration.
    if type(value) not in (str, int):
        raise ConfigurationError(f"{key} must be an integer")
    try:
        return asint(value)
    except ValueError:
        raise ConfigurationError(f"{key} must be an integer") from None


@dataclass(frozen=True)
class PowSettings:
    """Validated settings; to be constructed from the current TG2 config."""

    hmac_secret: str = field(repr=False)
    cost: int = DEFAULT_COST
    counter_min: int = DEFAULT_COUNTER_MIN
    counter_max: int = DEFAULT_COUNTER_MAX
    algorithm: str = "PBKDF2/SHA-256"
    challenge_ttl: int = DEFAULT_CHALLENGE_TTL

    def __post_init__(self):
        if type(self.hmac_secret) is not str or not self.hmac_secret.strip():
            raise ConfigurationError("altcha.hmac_secret must be a non-empty string")
        try:
            self.hmac_secret.encode("utf-8")
        except UnicodeEncodeError:
            raise ConfigurationError("altcha.hmac_secret must be valid UTF-8") from None

        if self.algorithm not in PBKDF2_ALGORITHMS:
            raise ConfigurationError("altcha.algorithm must be a supported PBKDF2 algorithm")
        _require_integer("cost", self.cost, 1, MAX_COST)
        _require_integer("counter_min", self.counter_min, 1, MAX_COUNTER)
        _require_integer("counter_max", self.counter_max, self.counter_min, MAX_COUNTER)
        # Keep configured lifetimes well below JavaScript's timestamp limit.
        _require_integer("challenge_ttl", self.challenge_ttl, 1, MAX_COST)

    @classmethod
    def from_config(cls, config):
        """Read ALTCHA settings from a TG2 configuration mapping."""
        return cls(
            hmac_secret=config.get("altcha.hmac_secret"),
            cost=_config_integer(config, "cost", DEFAULT_COST),
            counter_min=_config_integer(config, "counter_min", DEFAULT_COUNTER_MIN),
            counter_max=_config_integer(config, "counter_max", DEFAULT_COUNTER_MAX),
            algorithm=config.get("altcha.algorithm", "PBKDF2/SHA-256"),
            challenge_ttl=_config_integer(config, "challenge_ttl", DEFAULT_CHALLENGE_TTL),
        )


DEFAULT_CLEANUP_INTERVAL = 60


@dataclass(frozen=True)
class ReplaySettings:
    """The initial Beaker file backend's application-specific settings."""

    data_dir: str
    cleanup_interval: int = DEFAULT_CLEANUP_INTERVAL

    def __post_init__(self):
        if (type(self.data_dir) is not str or not self.data_dir.strip()
                or "\x00" in self.data_dir):
            raise ConfigurationError("altcha.storage_dir must be a non-empty directory path")
        _require_integer("storage_cleanup_interval", self.cleanup_interval, 1, MAX_COST)

    @classmethod
    def from_config(cls, config):
        """Read replay settings from a TG2 configuration mapping."""
        return cls(
            data_dir=config.get("altcha.storage_dir"),
            cleanup_interval=_config_integer(
                config, "storage_cleanup_interval", DEFAULT_CLEANUP_INTERVAL
            ),
        )
