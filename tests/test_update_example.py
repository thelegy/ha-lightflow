"""Run the example scripts without installing anything or restarting HA."""

from pathlib import Path

import pytest
import yaml
from homeassistant.core import callback
from homeassistant.setup import async_setup_component

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.mark.parametrize("version", ["new", "old", None])
async def test_update_main(hass, version):
    scripts = {
        name.replace("-", "_"): yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text())
        for name in ("update-main", "restart-after-lightflow-update")
    }
    assert await async_setup_component(hass, "script", {"script": scripts})
    entity = "update.lightflow"
    hass.states.async_set(entity, "off", {"installed_version": "old"})
    restarts = []

    @callback
    def install(call):
        assert call.data["version"] == "main"
        hass.states.async_set(entity, "off", {"installed_version": version})

    @callback
    def restart(call):
        restarts.append(call)

    hass.services.async_register("update", "install", install)
    hass.services.async_register("homeassistant", "restart", restart)
    await hass.services.async_call("script", "update_main", blocking=True)
    assert not restarts
    helper = "script.restart_after_lightflow_update"
    if version == "new":
        assert hass.states.is_state(helper, "on")
        await hass.async_block_till_done()
        assert len(restarts) == 1
    else:
        assert hass.states.is_state(helper, "off")
