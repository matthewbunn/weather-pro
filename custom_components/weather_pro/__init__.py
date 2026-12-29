"""Weather Pro: a full-screen weather app, in the menu and on the home screen."""

from homeassistant.components import frontend, panel_custom
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import TrackStates, async_track_state_change_filtered
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .commutes import COMMUTES, Commutes
from .const import APP_PATH, DOMAIN, PANEL_PATH
from .coordinator import (
    WeatherProConfigEntry,
    WeatherProCoordinator,
    async_forget_people,
)
from .people import person_of
from .vehicles import GARAGE, Garage
from .views import (
    AppView,
    CommuteView,
    DataView,
    GridView,
    VehiclesView,
    load_app_files,
)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Open the addresses, which Home Assistant can only do once."""
    integration = await async_get_integration(hass, DOMAIN)
    files = await hass.async_add_executor_job(load_app_files, str(integration.version))
    hass.http.register_view(AppView(files))
    hass.http.register_view(DataView())
    hass.http.register_view(GridView())
    hass.http.register_view(VehiclesView())
    hass.http.register_view(CommuteView())
    hass.data[GARAGE] = Garage(hass)
    await hass.data[GARAGE].async_load()
    hass.data[COMMUTES] = Commutes(hass)
    await hass.data[COMMUTES].async_load()

    async def briefing(call: ServiceCall) -> ServiceResponse:
        """Return the weather where each person is, in words. Only administrators get all."""
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError("Weather Pro is not running")
        found = entries[0].runtime_data.briefings()
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user and not user.is_admin:
            mine = person_of(hass, user_id)
            found = [one for one in found if one["person"] == mine]
        return {"people": found}

    hass.services.async_register(
        DOMAIN, "briefing", briefing, supports_response=SupportsResponse.ONLY
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: WeatherProConfigEntry) -> bool:
    """Start reading the weather and add the app to the menu."""
    coordinator = WeatherProCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    # Keeps the refresh going, so new alerts are noticed with no app open.
    entry.async_on_unload(coordinator.async_add_listener(lambda: None))

    tracked = async_track_state_change_filtered(
        hass, TrackStates(False, set(), {"person"}), coordinator.async_person_changed
    )
    entry.async_on_unload(tracked.async_remove)

    integration = await async_get_integration(hass, DOMAIN)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="weather-pro-panel",
        sidebar_title="Weather Pro",
        sidebar_icon="mdi:weather-partly-lightning",
        module_url=f"{APP_PATH}/panel.js?v={integration.version}",
        handle_safe_area=True,
    )
    entry.async_on_unload(lambda: frontend.async_remove_panel(hass, PANEL_PATH))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WeatherProConfigEntry) -> bool:
    """Nothing to unload beyond what the entry already cleans up."""
    return True


async def async_remove_entry(hass: HomeAssistant, entry: WeatherProConfigEntry) -> None:
    """Forget the vehicles and commutes, and where everybody was."""
    await hass.data[GARAGE].async_forget()
    await hass.data[COMMUTES].async_forget()
    await async_forget_people(hass)
