"""Configure the Lightflow hub, composite lamps and legacy entries."""

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.config_entries import (
    SOURCE_IMPORT,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
)
from homeassistant.const import CONF_NAME, EntityCapabilityAttribute, Platform
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from . import async_hide_members
from .const import (
    COMPOSITE,
    CONF_CIRCADIAN,
    CONF_DEFAULT_TRANSITION,
    CONF_DIM_TO_WARM,
    CONF_FADE_LIMIT,
    CONF_HIDDEN_MEMBER_IDS,
    CONF_JOIN_TIME,
    CONF_MAPPINGS,
    CONF_MEMBERS,
    CONF_RAW_NAMES,
    DEFAULT_FADE_LIMIT,
    DEFAULT_JOIN_TIME,
    DEFAULT_TRANSITION,
    DOMAIN,
    HUB,
    MANAGE_GROUPS,
    OPTIMIZE_GROUPS,
    wrapper_id,
)
from .curves import FIELDS, LINEAR, advanced, library, validate_yaml
from .entity_ids import TAKE_OVER, TRANSFERS, physical_ids, plan_transfers
from .output import available, member_kind
from .zigbee import is_zigbee_group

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


def _schema(values: Mapping[str, Any], *, hub: bool, curves=None) -> probatio.Schema:
    def field(key: str, initial: Any = probatio.UNDEFINED) -> probatio.Required:
        return probatio.Required(key, default=values.get(key, initial))

    fields = {
        field(CONF_MEMBERS): selector.EntitySelector(
            selector.EntitySelectorConfig(
                multiple=True,
                filter=selector.EntityWithDeviceFilterSelectorConfig(
                    domain=[Platform.LIGHT, Platform.SWITCH],
                ),
            )
        ),
        field(CONF_DEFAULT_TRANSITION, DEFAULT_TRANSITION): _seconds(0),
        field(CONF_FADE_LIMIT, DEFAULT_FADE_LIMIT): _seconds(0.1),
        field(CONF_JOIN_TIME, DEFAULT_JOIN_TIME): _seconds(0),
        field(CONF_CIRCADIAN, True): selector.BooleanSelector(),
        # Older entries used the daylight switch for both adjustments.
        field(
            CONF_DIM_TO_WARM, values.get(CONF_CIRCADIAN, True)
        ): selector.BooleanSelector(),
    }
    if hub:
        if curves:
            options = [selector.SelectOptionDict(value=LINEAR, label="Linear")]
            options.extend(
                selector.SelectOptionDict(value=k, label=c["name"])
                for k, c in curves.items()
            )
            for key in FIELDS:
                fields[field(key, LINEAR)] = selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options, mode=selector.SelectSelectorMode.DROPDOWN
                    )
                )
        fields[field(TAKE_OVER, True)] = selector.BooleanSelector()
        fields[field(MANAGE_GROUPS, False)] = selector.BooleanSelector()
        default = values.get("advanced", advanced({}))
        fields[probatio.Required("advanced", default=default)] = section(
            probatio.Schema(
                {
                    probatio.Required(
                        "yaml", default=default["yaml"]
                    ): selector.ObjectSelector()
                }
            ),
            {"collapsed": True},
        )
    else:
        fields[field(CONF_NAME)] = selector.TextSelector()
        fields[field("customize", False)] = selector.BooleanSelector()
    return probatio.Schema(fields)


class MappingSteps:
    """Shared brightness editor for composites and pre-hub entries."""

    _data: dict[str, Any]
    _mappings: dict[str, dict[str, Any]]
    _member: str

    def _name(self, member: str) -> str:
        state = self.hass.states.get(member)
        return state.name if state else member

    def _mapping(self, member: str) -> dict[str, Any]:
        if member in self._mappings:
            return self._mappings[member]
        return _BINARY if member_kind(self.hass, member) == "binary" else _DIMMER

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


class LightflowConfigFlow(MappingSteps, ConfigFlow, domain=DOMAIN):
    """Use one form by default, with optional per-member brightness settings."""

    VERSION = 2
    MINOR_VERSION = 3
    _entry: ConfigEntry | None = None

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry):
        return {COMPOSITE: CompositeFlow} if config_entry.unique_id == HUB else {}

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._entry = self._get_reconfigure_entry()
        return await self.async_step_user(user_input)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._entry
        if entry is None or entry.unique_id == HUB:
            return await self._hub(user_input)
        errors = {}
        if user_input is None:
            self._mappings = dict(entry.data.get(CONF_MAPPINGS, {}))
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
                if hidden := async_hide_members(self.hass, entry, members):
                    user_input[CONF_HIDDEN_MEMBER_IDS] = hidden
                return self.async_update_reload_and_abort(
                    entry,
                    title=name,
                    data=user_input,
                    reload_even_if_entry_is_unchanged=False,
                )

        return self.async_show_form(
            step_id="legacy",
            data_schema=_schema(user_input or entry.data, hub=False),
            errors=errors,
        )

    async_step_legacy = async_step_user

    async def async_step_import(self, import_data):
        """Create an empty hub with the same defaults as the user form."""
        return await self._hub(_schema({CONF_MEMBERS: []}, hub=True)({}))

    async def _hub(self, user_input):
        entry = self._entry
        # An open manual form can be canceled and must not block migration.
        await self.async_set_unique_id(
            HUB, raise_on_progress=self.source != SOURCE_IMPORT
        )
        if not entry:
            self._abort_if_unique_id_configured()
        errors = {}
        curves = library(entry.data) if entry else {}
        if user_input is None:
            self._original_curves = curves
        sources = physical_ids(entry) if entry else {}
        # Upgraded hubs with existing wrappers must explicitly opt in.
        values = {
            TAKE_OVER: not sources,
            **(entry.data if entry else {}),
            CONF_MEMBERS: list(sources.values()),
        }
        if user_input is not None:
            members = user_input[CONF_MEMBERS]
            reverse = {physical: key for key, physical in sources.items()}
            keys = [reverse.get(member, member) for member in members]
            if entry and curves != self._original_curves:
                return self.async_abort(reason="curves_changed")
            if reason := validate_yaml(user_input["advanced"]["yaml"]):
                errors["base"] = reason
            elif any(
                user_input.get(k, LINEAR) not in (LINEAR, *library(user_input))
                for k in FIELDS
            ):
                errors["base"] = "curve_in_use"
            elif members and (error := self._validate_members(members)):
                errors[CONF_MEMBERS] = error
            elif entry and (
                used := [
                    sub.title
                    for sub in entry.subentries.values()
                    if set(sub.data[CONF_MEMBERS]).difference(keys)
                ]
            ):
                return self.async_abort(
                    reason="still_used",
                    description_placeholders={"lamps": ", ".join(used)},
                )
            elif (
                transfers := plan_transfers(
                    self.hass, entry, keys, user_input[TAKE_OVER]
                )
            ) is None:
                errors[TAKE_OVER] = "id_conflict"
            else:
                if hidden := async_hide_members(self.hass, entry, members):
                    user_input[CONF_HIDDEN_MEMBER_IDS] = hidden
                user_input[CONF_MEMBERS] = keys
                user_input[TRANSFERS] = transfers
                if entry:
                    if CONF_RAW_NAMES in entry.data:
                        user_input[CONF_RAW_NAMES] = entry.data[CONF_RAW_NAMES]
                    return self.async_update_and_abort(entry, data=user_input)
                return self.async_create_entry(title="Lightflow", data=user_input)
            values = user_input

        return self.async_show_form(
            step_id="user",
            errors=errors,
            data_schema=_schema(values, hub=True, curves=curves),
        )

    def _validate_members(self, members: list[str]) -> str | None:
        if not members:
            return "empty_members"
        selected = set(members)
        if len(selected) != len(members):
            return "duplicate_member"
        for other in self._async_current_entries(include_ignore=False):
            if other is not self._entry and selected.intersection(
                physical_ids(other).values()
            ):
                return "member_in_use"

        registry = er.async_get(self.hass)
        for entity_id in members:
            if entity_id.partition(".")[0] not in (Platform.LIGHT, Platform.SWITCH):
                return "unsupported_member"
            registered = registry.async_get(entity_id)
            if is_zigbee_group(registered) or (
                registered and registered.platform in (DOMAIN, "group")
            ):
                return "group_member"
            state = self.hass.states.get(entity_id)
            if state is None or not available(state):
                if self._entry and entity_id in physical_ids(self._entry).values():
                    continue  # Keep a previously validated member while it is offline.
                return "unavailable_member"
            attrs = state.attributes
            if (
                EntityCapabilityAttribute.GROUP_ENTITIES in attrs
                or "entity_id" in attrs
            ):
                return "group_member"
        return None


class CompositeFlow(MappingSteps, ConfigSubentryFlow):
    """Select wrappers by source key so wrapper renames preserve mappings."""

    _editing = None

    async def async_step_reconfigure(self, user_input=None):
        self._editing = self._get_reconfigure_subentry()
        return await self.async_step_user(user_input)

    def _name(self, member):
        entity_id = er.async_get(self.hass).async_get_entity_id(
            Platform.LIGHT, DOMAIN, wrapper_id(self._entry_id, member)
        )
        return super()._name(entity_id or member)

    async def async_step_user(self, user_input=None):
        entry = self._get_entry()
        sources = entry.data[CONF_MEMBERS]
        previous = self._editing.data if self._editing else {}
        errors = {}
        if user_input is None:
            self._mappings = dict(previous.get(CONF_MAPPINGS, {}))
        else:
            name = user_input[CONF_NAME].strip()
            members = user_input[CONF_MEMBERS]
            if not name:
                errors[CONF_NAME] = "empty_name"
            if (
                not members
                or len(set(members)) != len(members)
                or set(members).difference(sources)
            ):
                errors[CONF_MEMBERS] = "invalid_members"
            if not errors:
                self._mappings = {
                    m: v for m, v in self._mappings.items() if m in members
                }
                self._data = {CONF_NAME: name, CONF_MEMBERS: members}
                if entry.data.get(MANAGE_GROUPS) or OPTIMIZE_GROUPS in previous:
                    self._data[OPTIMIZE_GROUPS] = user_input.get(
                        OPTIMIZE_GROUPS, previous.get(OPTIMIZE_GROUPS, True)
                    )
                if user_input.get("customize"):
                    return await self.async_step_mappings()
                if self._mappings:
                    self._data[CONF_MAPPINGS] = self._mappings
                if self._editing:
                    return self.async_update_and_abort(
                        entry,
                        self._get_reconfigure_subentry(),
                        title=name,
                        data=self._data,
                    )
                return self.async_create_entry(title=name, data=self._data)

        if not sources:
            return self.async_abort(reason="no_wrappers")
        values = user_input or previous
        options = {}
        if entry.data.get(MANAGE_GROUPS):
            options[
                probatio.Required(
                    OPTIMIZE_GROUPS, default=values.get(OPTIMIZE_GROUPS, True)
                )
            ] = selector.BooleanSelector()
        return self.async_show_form(
            step_id="user",
            errors=errors,
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_NAME, default=values.get(CONF_NAME, "")
                    ): selector.TextSelector(),
                    probatio.Required(
                        CONF_MEMBERS, default=values.get(CONF_MEMBERS, [])
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            multiple=True,
                            options=[
                                selector.SelectOptionDict(
                                    value=m, label=f"{self._name(m)} ({m})"
                                )
                                for m in sources
                            ],
                        )
                    ),
                    **options,
                    probatio.Required(
                        "customize", default=False
                    ): selector.BooleanSelector(),
                }
            ),
        )
