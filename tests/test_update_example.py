"""Run the example script without installing anything or restarting HA."""

from pathlib import Path

import pytest
import yaml
from homeassistant.core import callback
from homeassistant.setup import async_setup_component

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.mark.parametrize("version", ["new", "old", None])
async def test_update_main(hass, version):
    scripts = {
        "update_main": yaml.safe_load((EXAMPLES / "update-main.yaml").read_text())
    }
    assert await async_setup_component(hass, "script", {"script": scripts})
    entity = "update.lightflow"
    hass.states.async_set(entity, "off", {"installed_version": "old"})
    installs = []
    restarts = []

    @callback
    def install(call):
        installs.append(call)
        assert call.data["version"] == "main"
        hass.states.async_set(entity, "off", {"installed_version": version})

    @callback
    def restart(call):
        restarts.append(call)

    hass.services.async_register("update", "install", install)
    hass.services.async_register("homeassistant", "restart", restart)
    await hass.services.async_call("script", "update_main", blocking=True)
    assert not restarts
    if version == "new":
        # A second manual click during the delay must not install again.
        await hass.services.async_call("script", "update_main", blocking=True)
    await hass.async_block_till_done()
    assert len(installs) == 1
    assert len(restarts) == int(version == "new")
