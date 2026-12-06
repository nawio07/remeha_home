"""Water heater platform for Remeha Home hot water (DHW) zones."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_HALVES, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import RemehaHomeAPI
from .const import DOMAIN
from .coordinator import RemehaHomeUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

OP_ECO = "eco"
OP_SCHEDULE = "schedule"
OP_COMFORT = "comfort"

OPERATION_TO_API_MODE = {
    OP_ECO: "anti-frost",
    OP_SCHEDULE: "schedule",
    OP_COMFORT: "continuous-comfort",
}


def remeha_dhw_mode_to_operation(mode: str | None) -> str | None:
    """Map the dhwZoneMode reported by the dashboard to an operation mode.

    The API documentation only shows 'Off' and 'Scheduling', so the mapping is
    deliberately tolerant; the raw value is always exposed as an attribute.
    """
    if mode is None:
        return None
    m = mode.lower()
    if "schedul" in m:
        return OP_SCHEDULE
    if "comfort" in m:
        return OP_COMFORT
    if m in ("off", "antifrost", "anti-frost", "frostprotection", "eco", "reduced"):
        return OP_ECO
    return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Remeha Home water heater entities."""
    api = hass.data[DOMAIN][entry.entry_id]["api"]
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    entities = []
    for appliance in coordinator.data["appliances"]:
        for hot_water_zone in appliance["hotWaterZones"]:
            entities.append(
                RemehaHomeWaterHeater(api, coordinator, hot_water_zone["hotWaterZoneId"])
            )
    async_add_entities(entities)


class RemehaHomeWaterHeater(CoordinatorEntity, WaterHeaterEntity):
    """Remeha Home hot water zone."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_translation_key = "dhw"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_HALVES
    _attr_target_temperature_step = 0.5
    _attr_operation_list = [OP_ECO, OP_SCHEDULE, OP_COMFORT]
    _attr_supported_features = (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE
        | WaterHeaterEntityFeature.OPERATION_MODE
    )

    def __init__(
        self,
        api: RemehaHomeAPI,
        coordinator: RemehaHomeUpdateCoordinator,
        hot_water_zone_id: str,
    ) -> None:
        """Create the water heater entity."""
        super().__init__(coordinator)
        self.api = api
        self.hot_water_zone_id = hot_water_zone_id
        self._attr_unique_id = "_".join([DOMAIN, hot_water_zone_id, "water_heater"])

    @property
    def _data(self) -> dict:
        return self.coordinator.get_by_id(self.hot_water_zone_id) or {}

    @property
    def device_info(self) -> DeviceInfo:
        return self.coordinator.get_device_info(self.hot_water_zone_id)

    @property
    def available(self) -> bool:
        return super().available and bool(self._data)

    @property
    def current_operation(self) -> str | None:
        return remeha_dhw_mode_to_operation(self._data.get("dhwZoneMode"))

    @property
    def current_temperature(self) -> float | None:
        return self._data.get("dhwTemperature")

    @property
    def target_temperature(self) -> float | None:
        if self.current_operation == OP_ECO:
            return self._data.get("reducedSetpoint")
        return self._data.get("targetSetpoint", self._data.get("comfortSetPoint"))

    @property
    def min_temp(self) -> float:
        ranges = self._data.get("setPointRanges") or {}
        if self.current_operation == OP_ECO:
            return ranges.get("reducedSetpointMin", 10.0)
        return ranges.get("comfortSetpointMin", self._data.get("setPointMin", 40.0))

    @property
    def max_temp(self) -> float:
        ranges = self._data.get("setPointRanges") or {}
        if self.current_operation == OP_ECO:
            return ranges.get("reducedSetpointMax", 60.0)
        return ranges.get("comfortSetpointMax", self._data.get("setPointMax", 65.0))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self._data
        return {
            "remeha_mode": d.get("dhwZoneMode"),
            "dhw_status": d.get("dhwStatus"),
            "comfort_setpoint": d.get("comfortSetPoint"),
            "reduced_setpoint": d.get("reducedSetpoint"),
            "next_switch_time": d.get("nextSwitchTime"),
            "next_switch_activity": d.get("nextSwitchActivity"),
            "active_time_program": d.get("activeDwhTimeProgramNumber"),
        }

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        if operation_mode not in OPERATION_TO_API_MODE:
            raise ValueError(f"Unsupported operation mode: {operation_mode}")
        _LOGGER.debug("Set hot water mode to %s", operation_mode)
        await self.api.async_set_dhw_mode(
            self.hot_water_zone_id, OPERATION_TO_API_MODE[operation_mode]
        )
        await self.coordinator.async_request_refresh()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        if self.current_operation == OP_ECO:
            await self.api.async_set_dhw_reduced_setpoint(self.hot_water_zone_id, temperature)
        else:
            await self.api.async_set_dhw_comfort_setpoint(self.hot_water_zone_id, temperature)
        await self.coordinator.async_request_refresh()
