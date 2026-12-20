"""Exercise Lightflow through HA's real config entries and light services."""

import pytest
from homeassistant import bootstrap, loader
from homeassistant.components import light
from homeassistant.components.light import ColorMode, LightEntity, LightEntityFeature
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component


@pytest.fixture
async def hass(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    hass.config.skip_pip = True
    loader.async_setup(hass)
    hass.config_entries = ConfigEntries(hass, {})
    assert await bootstrap.async_load_base_functionality(hass)
    assert await async_setup_component(hass, "light", {})
    await hass.async_start()
    try:
        yield hass
    finally:
        await hass.async_stop()


class Bulb(LightEntity):
    """Record the native commands and report their destinations immediately."""

    _attr_should_poll = False
    _attr_supported_features = LightEntityFeature.TRANSITION

    def __init__(self, entity_id, modes, brightness):
        self.entity_id = self._attr_unique_id = entity_id
        self._attr_supported_color_modes = modes or {ColorMode.BRIGHTNESS}
        self._attr_color_mode = min(self._attr_supported_color_modes)
        self._attr_is_on = bool(brightness)
        self._attr_brightness = brightness
        self.calls = []

    async def async_turn_on(self, **kwargs):
        self.calls.append(("turn_on", kwargs))
        self._attr_is_on = True
        self._attr_brightness = kwargs.get("brightness", self.brightness or 255)
        if "color_temp_kelvin" in kwargs:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_color_temp_kelvin = kwargs["color_temp_kelvin"]
        if "hs_color" in kwargs:
            self._attr_color_mode = ColorMode.HS
            self._attr_hs_color = kwargs["hs_color"]
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self.calls.append(("turn_off", kwargs))
        self._attr_is_on = False
        self.async_write_ha_state()


@pytest.fixture
def add_bulb(hass):
    async def add(entity_id, *, modes=None, brightness=None):
        bulb = Bulb(entity_id, modes, brightness)
        await hass.data[light.DATA_COMPONENT].async_add_entities([bulb])
        return bulb

    return add


@pytest.fixture
def add_lamp(hass):
    async def add(*bulbs, name="Study", mappings=None, **options):
        flow = hass.config_entries.flow
        form = await flow.async_init("lightflow", context={"source": "user"})
        result = await flow.async_configure(
            form["flow_id"],
            {
                "name": name,
                "members": [bulb.entity_id for bulb in bulbs],
                "customize": bool(mappings),
                **options,
            },
        )
        if mappings:
            for member, mapping in mappings.items():
                await flow.async_configure(form["flow_id"], {"member": member})
                await flow.async_configure(form["flow_id"], mapping)
            result = await flow.async_configure(form["flow_id"], {"member": "save"})
        await hass.async_block_till_done()
        return result["result"].entry_id

    return add
