"""The form: what the place is called, and where it is."""

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlowWithReload,
    SubentryFlowResult,
)
from homeassistant.const import CONF_LATITUDE, CONF_LOCATION, CONF_LONGITUDE, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    LocationSelector,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from . import driving, house
from .const import CONF_KIND, CONF_PERSON, CONF_WATCHED, DOMAIN, VEHICLE


class WeatherProConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up, or later move, the one place the app shows."""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        """Offer the settings."""
        return WeatherProOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Offer to add vehicles."""
        return {VEHICLE: VehicleFlow}

    def _form(self, step: str, name: str, lat: float, lon: float) -> ConfigFlowResult:
        place = {CONF_LATITUDE: lat, CONF_LONGITUDE: lon}
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=name): TextSelector(),
                    vol.Required(CONF_LOCATION, default=place): LocationSelector(),
                }
            ),
        )

    @staticmethod
    def _data(user_input: dict[str, Any]) -> dict[str, Any]:
        place = user_input[CONF_LOCATION]
        return {
            CONF_NAME: user_input[CONF_NAME],
            CONF_LATITUDE: place[CONF_LATITUDE],
            CONF_LONGITUDE: place[CONF_LONGITUDE],
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Suggest Home Assistant's own home."""
        if user_input is not None:
            return self.async_create_entry(
                title="Weather Pro", data=self._data(user_input)
            )
        home = self.hass.config
        return self._form("user", home.location_name, home.latitude, home.longitude)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the name or the place."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            return self.async_update_reload_and_abort(
                entry, data=self._data(user_input)
            )
        old = entry.data
        return self._form(
            "reconfigure", old[CONF_NAME], old[CONF_LATITUDE], old[CONF_LONGITUDE]
        )


class WeatherProOptionsFlow(OptionsFlowWithReload):
    """Pick what to watch when it rains."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Suggest what is watched now. An empty list turns the warnings off."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_WATCHED: user_input.get(CONF_WATCHED, [])}
            )
        watched = self.config_entry.options.get(CONF_WATCHED)
        if watched is None:
            watched = house.find(self.hass)
        picker = EntitySelector(
            EntitySelectorConfig(domain=list(house.WATCHED), multiple=True)
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Optional(CONF_WATCHED): picker}), {CONF_WATCHED: watched}
            ),
        )


class VehicleFlow(ConfigSubentryFlow):
    """Add or change a vehicle to get driving advice for."""

    _FORM = vol.Schema(
        {
            vol.Required(CONF_NAME): TextSelector(),
            vol.Required(CONF_KIND): SelectSelector(
                SelectSelectorConfig(
                    options=list(driving.KINDS),
                    mode=SelectSelectorMode.LIST,
                    translation_key=CONF_KIND,
                )
            ),
            vol.Optional(CONF_PERSON): EntitySelector(
                EntitySelectorConfig(domain="person")
            ),
        }
    )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a vehicle."""
        if user_input is not None:
            return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)
        return self.async_show_form(step_id="user", data_schema=self._FORM)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Change a vehicle."""
        vehicle = self._get_reconfigure_subentry()
        if user_input is not None:
            return self.async_update_and_abort(
                self._get_entry(), vehicle, title=user_input[CONF_NAME], data=user_input
            )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(self._FORM, vehicle.data),
        )
