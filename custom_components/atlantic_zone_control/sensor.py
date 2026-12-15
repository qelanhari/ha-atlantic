"""Diagnostic sensors: the zone control's error code, when each room's reading moved.

A room thermostat with flat batteries is not reported unavailable: its zone
keeps the last temperature it sent. Two things give it away:

- The zone control's `core:ErrorCodeState` goes non-zero (211 on 2026-12-15,
  back to 0 the moment Malo's batteries were changed, 43 s before its
  temperature came back). The code does not say which room.
- That room's reading stops moving. Overkiz only sends changes, never a
  heartbeat, so the time of the last change is all there is. A working
  thermostat held still at most 10 h over May–December 2026; dead ones froze
  for 17 h to 8 days.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pyoverkiz.enums import OverkizState, UIWidget

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
)
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import AtlanticZoneControlConfigEntry
from .coordinator import OverkizDataUpdateCoordinator
from .entity import OverkizEntity

ERROR_CODE_STATE = "core:ErrorCodeState"
ATTR_TEMPERATURE = "temperature"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AtlanticZoneControlConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the diagnostic sensors."""
    coordinator = entry.runtime_data.coordinator
    entities: list[SensorEntity] = []

    for device in entry.runtime_data.platforms.get(Platform.CLIMATE, []):
        if device.widget == UIWidget.ATLANTIC_PASS_APC_ZONE_CONTROL:
            entities.append(ZoneControlErrorCode(device.device_url, coordinator))
        elif device.widget == UIWidget.ATLANTIC_PASS_APC_HEATING_AND_COOLING_ZONE:
            entities.append(
                ZoneTemperatureLastChange(device.device_url, coordinator)
            )

    async_add_entities(entities)


class ZoneControlErrorCode(OverkizEntity, SensorEntity):
    """The zone control's error code; 0 when all is well."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:alert-circle-outline"

    def __init__(
        self, device_url: str, coordinator: OverkizDataUpdateCoordinator
    ) -> None:
        """Name the sensor after its role, not the device."""
        super().__init__(device_url, coordinator)
        self._attr_name = "Error code"
        self._attr_unique_id = f"{device_url}-error_code"

    @property
    def native_value(self) -> int | None:
        """Return the code, or None while the device has not reported one."""
        value = self.executor.select_state(ERROR_CODE_STATE)
        return None if value is None else int(value)


class ZoneTemperatureLastChange(OverkizEntity, RestoreSensor):
    """When the zone's room temperature last moved.

    The time and the value it moved to are restored across restarts: a
    thermostat that died before a restart would otherwise look fresh again.
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:thermometer-check"

    def __init__(
        self, device_url: str, coordinator: OverkizDataUpdateCoordinator
    ) -> None:
        """Attach to the zone's device, named after the room."""
        super().__init__(device_url, coordinator)
        self._attr_name = f"{self.device.label} last temperature change"
        self._attr_unique_id = f"{device_url}-last_temperature_change"
        self._attr_native_value: datetime | None = None
        self._last_temperature: float | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the last change, then compare with what the cloud says now."""
        await super().async_added_to_hass()
        if (data := await self.async_get_last_sensor_data()) and isinstance(
            data.native_value, datetime
        ):
            self._attr_native_value = data.native_value
        if (state := await self.async_get_last_state()) is not None:
            self._last_temperature = state.attributes.get(ATTR_TEMPERATURE)
        self._track()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Stamp the time whenever the reading differs from the last one."""
        self._track()
        super()._handle_coordinator_update()

    def _track(self) -> None:
        temperature = self._temperature()
        if temperature is None:
            return
        if temperature != self._last_temperature or self._attr_native_value is None:
            self._attr_native_value = dt_util.utcnow()
            self._last_temperature = temperature

    def _temperature(self) -> float | None:
        """Read the zone's sensor, which sits at the zone's index + 1."""
        if self.index_device_url is None:
            return None
        sensor = self.executor.linked_device(int(self.index_device_url) + 1)
        if sensor is None or not (
            state := sensor.states.get(OverkizState.CORE_TEMPERATURE)
        ):
            return None
        return float(state.value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the value the time refers to; it is restored with it."""
        return {ATTR_TEMPERATURE: self._last_temperature}
