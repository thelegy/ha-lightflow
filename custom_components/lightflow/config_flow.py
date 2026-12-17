"""Configure an ordered set of physical lights as one Lightflow lamp."""

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.components import light
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import (
    ATTR_SUPPORTED_FEATURES,
    CONF_NAME,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    EntityCapabilityAttribute,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .const import (
    CONF_CIRCADIAN,
    CONF_FADE_LIMIT,
    CONF_JOIN_TIME,
    CONF_MEMBERS,
    DEFAULT_FADE_LIMIT,
    DEFAULT_JOIN_TIME,
    DOMAIN,
)


def _seconds(minimum: float) -> selector.Selector[selector.NumberSelectorConfig]:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=6553,  # Home Assistant's light transition limit
            step=0.1,
            mode=selector.NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )
    )


def _schema(values: Mapping[str, Any]) -> probatio.Schema:
    def field(key: str, initial: Any = probatio.UNDEFINED) -> probatio.Required:
        return probatio.Required(key, default=values.get(key, initial))

    return probatio.Schema(
        {
            field(CONF_NAME): selector.TextSelector(),
            field(CONF_MEMBERS): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    multiple=True,
                    reorder=True,
                    filter=selector.EntityWithDeviceFilterSelectorConfig(
                        domain=light.DOMAIN,
                        supported_features=["light.LightEntityFeature.TRANSITION"],
                    ),
                )
            ),
            field(CONF_FADE_LIMIT, DEFAULT_FADE_LIMIT): _seconds(0.1),
            field(CONF_JOIN_TIME, DEFAULT_JOIN_TIME): _seconds(0),
            field(CONF_CIRCADIAN, True): selector.BooleanSelector(),
        }
    )


class LightflowConfigFlow(ConfigFlow, domain=DOMAIN):
    """Use one form for creation and reconfiguration."""

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_user(user_input)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = (
            self._get_reconfigure_entry() if self.source == SOURCE_RECONFIGURE else None
        )
        errors = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            user_input[CONF_NAME] = name
            if not name:
                errors[CONF_NAME] = "empty_name"
            if error := self._validate_members(user_input[CONF_MEMBERS], entry):
                errors[CONF_MEMBERS] = error
            if not errors:
                if entry:
                    return self.async_update_reload_and_abort(
                        entry,
                        title=name,
                        data=user_input,
                        reload_even_if_entry_is_unchanged=False,
                    )
                return self.async_create_entry(title=name, data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=_schema(user_input or (entry.data if entry else {})),
            errors=errors,
        )

    def _validate_members(
        self, members: list[str], entry: ConfigEntry | None
    ) -> str | None:
        if not members:
            return "empty_members"
        selected = set(members)
        if len(selected) != len(members):
            return "duplicate_member"
        for other in self._async_current_entries(include_ignore=False):
            if other is not entry and selected.intersection(other.data[CONF_MEMBERS]):
                return "member_in_use"

        registry = er.async_get(self.hass)
        for entity_id in members:
            registered = registry.async_get(entity_id)
            if registered and registered.platform in (DOMAIN, "group"):
                return "group_member"
            state = self.hass.states.get(entity_id)
            if not state or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                if entry and entity_id in entry.data[CONF_MEMBERS]:
                    continue  # Keep a previously validated bulb while it is offline.
                return "unavailable_member"
            attrs = state.attributes
            if (
                EntityCapabilityAttribute.GROUP_ENTITIES in attrs
                or "entity_id" in attrs
            ):
                return "group_member"
            modes = attrs.get(light.ATTR_SUPPORTED_COLOR_MODES)
            features = attrs.get(ATTR_SUPPORTED_FEATURES, 0)
            if (
                state.domain != light.DOMAIN
                or not light.brightness_supported(modes)
                or not features & light.LightEntityFeature.TRANSITION
            ):
                return "unsupported_member"
        return None
