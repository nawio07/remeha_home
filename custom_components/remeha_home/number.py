"""Number platform for Remeha Home hot water setpoints."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import RemehaHomeAPI
from .const import DOMAIN
from .coordinator import RemehaHomeUpdateCoordinator


@dataclass(frozen=True, kw_only=True)
class RemehaDhwNumberDescription(NumberEntityDescription):
    """Describes a hot water setpoint number."""

    data_key: str
    range_min_key: str
    range_max_key: str
    default_min: float
    default_max: float
    comfort: bool


DHW_NUMBERS = [
    RemehaDhwNumberDescription(
        key="dhw_comfort_setpoint",
        translation_key="dhw_comfort_setpoint",
        name="Comfort setpoint",
        data_key="comfortSetPoint",
        range_min_key="comfortSetpointMin",
        range_max_key="comfortSetpointMax",
        default_min=40.0,
        default_max=65.0,
        comfort=True,
    ),
    RemehaDhwNumberDescription(
        key="dhw_reduced_setpoint",
        translation_key="dhw_reduced_setpoint",
        name="Reduced setpoint",
        data_key="reducedSetpoint",
        range_min_key="reducedSetpointMin",
        range_max_key="reducedSetpointMax",
        default_min=10.0,
        default_max=60.0,
        comfort=False,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Remeha Home number entities."""
    api = hass.data[DOMAIN][entry.entry_id]["api"]
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    entities = []
    for appliance in coordinator.data["appliances"]:
        for hot_water_zone in appliance["hotWaterZones"]:
            for description in DHW_NUMBERS:
                entities.append(
                    RemehaDhwSetpointNumber(
                        api, coordinator, hot_water_zone["hotWaterZoneId"], description
                    )
                )
    async_add_entities(entities)


class RemehaDhwSetpointNumber(CoordinatorEntity, NumberEntity):
    """A hot water setpoint (comfort or eco)."""

    _attr_has_entity_name = True
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX
    entity_description: RemehaDhwNumberDescription

    def __init__(
        self,
        api: RemehaHomeAPI,
        coordinator: RemehaHomeUpdateCoordinator,
        hot_water_zone_id: str,
        description: RemehaDhwNumberDescription,
    ) -> None:
        super().__init__(coordinator)
        self.api = api
        self.hot_water_zone_id = hot_water_zone_id
        self.entity_description = description
        self._attr_unique_id = "_".join([DOMAIN, hot_water_zone_id, description.key])

    @property
    def _data(self) -> dict:
        return self.coordinator.get_by_id(self.hot_water_zone_id) or {}

    @property
    def device_info(self) -> DeviceInfo:
        return self.coordinator.get_device_info(self.hot_water_zone_id)

    @property
    def available(self) -> bool:
        return super().available and self._data.get(self.entity_description.data_key) is not None

    @property
    def native_value(self) -> float | None:
        return self._data.get(self.entity_description.data_key)

    @property
    def native_min_value(self) -> float:
        ranges = self._data.get("setPointRanges") or {}
        return ranges.get(self.entity_description.range_min_key, self.entity_description.default_min)

    @property
    def native_max_value(self) -> float:
        ranges = self._data.get("setPointRanges") or {}
        return ranges.get(self.entity_description.range_max_key, self.entity_description.default_max)

    async def async_set_native_value(self, value: float) -> None:
        if self.entity_description.comfort:
            await self.api.async_set_dhw_comfort_setpoint(self.hot_water_zone_id, value)
        else:
            await self.api.async_set_dhw_reduced_setpoint(self.hot_water_zone_id, value)
        await self.coordinator.async_request_refresh()
