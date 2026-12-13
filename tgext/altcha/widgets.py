"""Optional standard ToscaWidgets2 ALTCHA form field."""

import json

from tg import url
from tgext.pluggable import plug_url
import tw2.core as twc
from tw2.forms.widgets import FormField

from .pow import _validated_context
from .validators import AltchaValidator


class _AltchaModuleLink(twc.JSLink):
    """A native TW2 resource referencing the pluggable's ES module."""

    # TW2's ordinary JSLink template hard-codes text/javascript.
    template = "tgext.altcha.templates.module_script"

    def prepare(self):
        self.link = url("/_pluggable/tgext.altcha/js/altcha-form.js")
        super().prepare()


class AltchaField(FormField):
    """A form field that uses the common replay-protected ALTCHA service."""

    template = "tgext.altcha.templates.altcha_field"
    validator = AltchaValidator
    resources = [_AltchaModuleLink]

    context = twc.Param(
        "Trusted signed context configured on the field definition",
        default=None, request_local=False,
    )

    # All omitted options are left to the upstream widget. More advanced
    # JSON-compatible options can be passed through configuration.
    auto = twc.Param("Upstream automatic verification mode", default=None, attribute=True)
    display_mode = twc.Param("Upstream display mode", default=None, attribute=True, view_name="display")
    type = twc.Param("Upstream checkbox type", default=None, attribute=True)
    language = twc.Param("Upstream language override", default=None, attribute=True)
    theme = twc.Param("Upstream theme override", default=None, attribute=True)
    workers = twc.Param("Upstream worker count override", default=None, attribute=True)
    configuration = twc.Param("Additional upstream widget configuration", default=None)

    @classmethod
    def post_define(cls):
        # Widget.post_define has already instantiated its validator, including
        # a consumer's AltchaValidator subclass. Keep issuance and verification
        # on a single trusted context. Do not silently replace protection
        # with a generic or non-required validator.
        validator = cls.validator
        if not isinstance(validator, AltchaValidator) or not validator.required:
            raise twc.ParameterError("AltchaField requires a required AltchaValidator")

        context = cls.context if cls.context is not None else validator.expected_context
        cls.context = _validated_context(context)
        cls.validator = validator.clone(expected_context=cls.context)

    def prepare(self):
        # Never render a previously submitted or consumed solution, even when
        # TW2 redisplays the validated widget after another field fails.
        self.value = None
        super().prepare()
        self.safe_modify("attrs")
        self.attrs.pop("value", None)

        if "challenge" in self.attrs or "configuration" in self.attrs:
            raise twc.ParameterError("Use AltchaField context and configuration parameters")

        if not isinstance(self.validator, AltchaValidator) or not self.validator.required:
            raise twc.ParameterError("AltchaField requires a required AltchaValidator")

        context = _validated_context(self.validator.expected_context)
        params = (None if context is None else {
            "context": json.dumps(context, separators=(",", ":"), ensure_ascii=True),
        })
        self.attrs["challenge"] = plug_url("tgext.altcha", "/challenge", params=params)
        self.attrs["data-tgext-altcha"] = "true"

        if self.configuration is not None:
            if type(self.configuration) is not dict:
                raise twc.ParameterError("ALTCHA configuration must be a dictionary")
            # The challenge URL, field name and server-side submission flow
            # are managed by the integration, not advanced widget options.
            reserved = {"challenge", "name", "form", "verifyUrl", "setCookie"}
            if reserved.intersection(self.configuration):
                raise twc.ParameterError("ALTCHA configuration overrides an integration option")
            try:
                self.attrs["configuration"] = json.dumps(
                    self.configuration, separators=(",", ":"), allow_nan=False
                )
            except (ValueError, TypeError, RecursionError):
                raise twc.ParameterError("Invalid JSON-compatible ALTCHA configuration") from None

        self.attrs = {key: value for key, value in self.attrs.items() if value is not None}
