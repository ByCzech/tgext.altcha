"""Application-local service configuration using standard TG2 facilities."""

from tg import ApplicationConfigurator, config
from tg.configurator.base import ConfigReadyConfigurationAction, ConfigurationComponent
from tgext.pluggable import plugged

from .configuration import ConfigurationError, PowSettings, ReplaySettings
from .service import AltchaService
from .storage.beaker import BeakerFileStorage


_SERVICE_KEY = "tgext.altcha.service"


def _configure_service(conf):
    # The service belongs to the completed application configuration, never
    # the configurator blueprint or a process-wide singleton.
    if _SERVICE_KEY in conf:
        if not isinstance(conf[_SERVICE_KEY], AltchaService):
            raise ConfigurationError("Invalid ALTCHA service configuration")
        return
    pow_settings = PowSettings.from_config(conf)
    replay_settings = ReplaySettings.from_config(conf)
    storage = BeakerFileStorage(replay_settings)
    conf[_SERVICE_KEY] = AltchaService(pow_settings, storage)


class _AltchaConfigurationComponent(ConfigurationComponent):
    id = "tgext.altcha"

    def get_actions(self):
        return (ConfigReadyConfigurationAction(self._setup),)

    def _setup(self, conf, app):
        if "tgext.altcha" not in plugged(conf):
            raise ConfigurationError("Activate tgext.altcha through tgext.pluggable.plug()")
        _configure_service(conf)


def _legacy_config_setup(configurator, conf):
    # AppConfig registers process-wide hooks. Do not initialize an unrelated
    # application, and make repeated hook registration harmless.
    if "tgext.altcha" in plugged(conf):
        _configure_service(conf)


def register_service(configurator):
    if isinstance(configurator, ApplicationConfigurator):
        configurator.register(_AltchaConfigurationComponent)
    else:
        # TG2 2.5 still offers its legacy AppConfig interface. Unlike the
        # legacy startup hook, config_setup does not trap exceptions.
        configurator.register_hook("config_setup", _legacy_config_setup)


def _current_service() -> AltchaService:
    service = config.get(_SERVICE_KEY)
    if "tgext.altcha" not in plugged() or not isinstance(service, AltchaService):
        raise ConfigurationError("tgext.altcha is not initialized in the current TG2 application")
    return service
