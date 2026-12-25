""" Integration for 4heat"""
import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_MONITORED_CONDITIONS,
    CONF_NAME,
    Platform,
)
from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .const import (
    ATTR_MARKER,
    ATTR_READING_ID,
    ATTR_STOVE_ID,
    CONF_MODE,
    DATA_COORDINATOR,
    DOMAIN,
    RECIPES,
)
from .coordinator import FourHeatDataUpdateCoordinator

PLATFORMS = [
    Platform.SENSOR, Platform.SWITCH, Platform.NUMBER, Platform.SELECT,
    Platform.BINARY_SENSOR, Platform.BUTTON,
]

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required(CONF_NAME): cv.string,
                vol.Required(CONF_HOST): cv.string,
                vol.Optional(CONF_MODE, default=False): cv.boolean,
                vol.Optional(CONF_MONITORED_CONDITIONS): cv.ensure_list,
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


async def async_setup(hass, config):
    """Platform setup, do nothing."""
    hass.data.setdefault(DOMAIN, {})

    if DOMAIN not in config:
        return True

    hass.async_create_task(
        hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_IMPORT}, data=dict(config[DOMAIN])
        )
    )
    return True



def _remove_obsolete_entities(hass, entry, coordinator):
    """Retire the previous layout for this entry, including restored duplicates."""
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_redpod_"
    old_panel = {
        f"{entry.entry_id}_{key}" for key in (
            "combustion_phase", "room_fan_level", "extractor_speed",
            "combustion_setting", "room_fan", "hopper_alarm",
            "pellet_recipe", "air_recipe", "set_pellet_recipe", "set_air_recipe",
        )
    }
    # Recipe numbers now provide both the setting and its readback.
    obsolete = {prefix + key for key in RECIPES.values()}
    if not coordinator.supports_reset:
        obsolete.add(prefix + "reset_error")
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.platform != DOMAIN:
            continue
        uid = item.unique_id
        # Generic sensors and switches used <device name>_<five digit register>.
        suffix = uid.rpartition("_")[2]
        generic = (
            item.domain in ("switch", "sensor")
            and not uid.startswith(prefix)
            and len(suffix) == 5 and suffix.isdigit()
        )
        if (
            uid in old_panel or uid in obsolete
            or (coordinator.redpod and generic)
            or (not coordinator.redpod and uid.startswith(prefix))
        ):
            registry.async_remove(item.entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Load the saved entities."""
    coordinator = FourHeatDataUpdateCoordinator(hass, entry)

    await coordinator.async_refresh()

    if not coordinator.last_update_success:
        raise ConfigEntryNotReady

    if "edit_recipes" in entry.options:
        options = dict(entry.options)
        del options["edit_recipes"]
        hass.config_entries.async_update_entry(entry, options=options)
    _remove_obsolete_entities(hass, entry, coordinator)

    hass.data[DOMAIN][entry.entry_id] = {
        DATA_COORDINATOR: coordinator,
    }


    async def async_handle_set_value(call):
        """Only write explicit values to writable raw sensors."""
        entity_id = call.data.get("entity_id", "")
        state = hass.states.get(entity_id) if valid_entity_id(entity_id) else None
        attrs = state.attributes if state else {}
        runtime = hass.data[DOMAIN].get(attrs.get(ATTR_STOVE_ID))
        if not runtime or attrs.get(ATTR_MARKER) != "B" or ATTR_READING_ID not in attrs:
            raise HomeAssistantError("Select a writable 4Heat sensor")

        value = call.data.get("value")
        if isinstance(value, str) and valid_entity_id(value):
            source = hass.states.get(value)
            value = source.state if source else None
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError as err:
                raise HomeAssistantError("Expected a numeric setting") from err
        target = runtime[DATA_COORDINATOR]
        await target.async_set_value(attrs[ATTR_READING_ID], value)
        await target.async_request_refresh()

    hass.services.async_register(DOMAIN, "set_value", async_handle_set_value)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Apply profile options on all supported Home Assistant versions."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload all platforms so the integration can be reloaded."""
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, "set_value")
        return True
    return False
