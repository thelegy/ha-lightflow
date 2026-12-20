"""Configure lights and switches as one Lightflow lamp."""

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME, EntityCapabilityAttribute, Platform
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from . import async_hide_members
from .const import (
    CONF_CIRCADIAN,
    CONF_DIM_TO_WARM,
    CONF_FADE_LIMIT,
    CONF_HIDDEN_MEMBER_IDS,
    CONF_HIDE_MEMBERS,
    CONF_JOIN_TIME,
    CONF_MAPPINGS,
    CONF_MEMBERS,
    DEFAULT_FADE_LIMIT,
    DEFAULT_JOIN_TIME,
    DOMAIN,
)
from .output import available, is_binary

_DIMMER = {"start": 0, "end": 100, "maximum": 100}
_BINARY = {"threshold": 0}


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


def _schema(values: Mapping[str, Any], *, new_lamp: bool) -> probatio.Schema:
    def field(key: str, initial: Any = probatio.UNDEFINED) -> probatio.Required:
        return probatio.Required(key, default=values.get(key, initial))

    return probatio.Schema(
        {
            field(CONF_NAME): selector.TextSelector(),
            field(CONF_MEMBERS): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    multiple=True,
                    filter=selector.EntityWithDeviceFilterSelectorConfig(
                        domain=[Platform.LIGHT, Platform.SWITCH],
                    ),
                )
            ),
            field(CONF_HIDE_MEMBERS, new_lamp): selector.BooleanSelector(),
            field(CONF_FADE_LIMIT, DEFAULT_FADE_LIMIT): _seconds(0.1),
            field(CONF_JOIN_TIME, DEFAULT_JOIN_TIME): _seconds(0),
            field(CONF_CIRCADIAN, True): selector.BooleanSelector(),
            # Older entries used the daylight switch for both adjustments.
            field(
                CONF_DIM_TO_WARM, values.get(CONF_CIRCADIAN, True)
            ): selector.BooleanSelector(),
            field("customize", False): selector.BooleanSelector(),
        }
    )


class LightflowConfigFlow(ConfigFlow, domain=DOMAIN):
    """Use one form by default, with optional per-member brightness settings."""

    VERSION = 2
    _entry: ConfigEntry | None = None
    _data: dict[str, Any]
    _mappings: dict[str, dict[str, Any]]
    _member: str

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._entry = self._get_reconfigure_entry()
        return await self.async_step_user(user_input)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._entry
        errors = {}
        if user_input is None:
            self._mappings = dict(entry.data.get(CONF_MAPPINGS, {})) if entry else {}
        else:
            name = user_input[CONF_NAME].strip()
            user_input[CONF_NAME] = name
            members = user_input[CONF_MEMBERS]
            if not name:
                errors[CONF_NAME] = "empty_name"
            if error := self._validate_members(members):
                errors[CONF_MEMBERS] = error
            if not errors:
                self._mappings = {
                    key: value
                    for key, value in self._mappings.items()
                    if key in members
                }
                if user_input.pop("customize", False):
                    self._data = user_input
                    return await self.async_step_mappings()
                if self._mappings:
                    user_input[CONF_MAPPINGS] = self._mappings
                if hidden := async_hide_members(
                    self.hass, entry, members if user_input[CONF_HIDE_MEMBERS] else []
                ):
                    user_input[CONF_HIDDEN_MEMBER_IDS] = hidden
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
            data_schema=_schema(
                user_input or (entry.data if entry else {}), new_lamp=entry is None
            ),
            errors=errors,
        )

    def _name(self, member: str) -> str:
        state = self.hass.states.get(member)
        return state.name if state else member

    def _mapping(self, member: str) -> dict[str, Any]:
        if member in self._mappings:
            return self._mappings[member]
        return _BINARY if is_binary(self.hass, member) else _DIMMER

    async def async_step_mappings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._member = user_input["member"]
            if self._member == "save":
                # Check member ownership again in case another flow finished first.
                return await self.async_step_user(self._data)
            if self._member != "reset":
                return await self.async_step_mapping()
            self._mappings.clear()

        options = [selector.SelectOptionDict(value="save", label="Save lamp")]
        for member in self._data[CONF_MEMBERS]:
            mapping = self._mapping(member)
            if "threshold" in mapping:
                threshold = mapping["threshold"]
                summary = f"on at ≥{threshold:g}%" if threshold else "on above 0%"
            elif "points" in mapping:
                summary = "legacy curve (editing replaces it)"
            else:
                summary = f"{mapping['start']:g}–{mapping['end']:g}% → 0–{mapping['maximum']:g}%"
            options.append(
                selector.SelectOptionDict(
                    value=member, label=f"{self._name(member)} · {summary}"
                )
            )
        if self._mappings:
            options.append(
                selector.SelectOptionDict(value="reset", label="Reset all to defaults")
            )
        return self.async_show_form(
            step_id="mappings",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        "member", default="save"
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options, mode=selector.SelectSelectorMode.LIST
                        )
                    )
                }
            ),
        )

    async def async_step_mapping(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        mapping = self._mapping(self._member)
        defaults = _BINARY if "threshold" in mapping else _DIMMER
        errors = {}
        if user_input is not None:
            if "start" in user_input and user_input["start"] >= user_input["end"]:
                errors["end"] = "invalid_range"
            else:
                if user_input == defaults:
                    self._mappings.pop(self._member, None)
                else:
                    self._mappings[self._member] = user_input
                return await self.async_step_mappings()

        values = user_input or mapping
        return self.async_show_form(
            step_id="mapping",
            description_placeholders={"member": self._name(self._member)},
            errors=errors,
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        field, default=values[field]
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=1 if field == "maximum" else 0,
                            max=100,
                            step="any",
                            mode=selector.NumberSelectorMode.BOX,
                            unit_of_measurement="%",
                        )
                    )
                    for field in defaults
                }
            ),
        )

    def _validate_members(self, members: list[str]) -> str | None:
        if not members:
            return "empty_members"
        selected = set(members)
        if len(selected) != len(members):
            return "duplicate_member"
        for other in self._async_current_entries(include_ignore=False):
            if other is not self._entry and selected.intersection(
                other.data[CONF_MEMBERS]
            ):
                return "member_in_use"

        registry = er.async_get(self.hass)
        for entity_id in members:
            if entity_id.partition(".")[0] not in (Platform.LIGHT, Platform.SWITCH):
                return "unsupported_member"
            registered = registry.async_get(entity_id)
            if registered and registered.platform in (DOMAIN, "group"):
                return "group_member"
            state = self.hass.states.get(entity_id)
            if state is None or not available(state):
                if self._entry and entity_id in self._entry.data[CONF_MEMBERS]:
                    continue  # Keep a previously validated member while it is offline.
                return "unavailable_member"
            attrs = state.attributes
            if (
                EntityCapabilityAttribute.GROUP_ENTITIES in attrs
                or "entity_id" in attrs
            ):
                return "group_member"
        return None
