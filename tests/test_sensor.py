"""Diagnostic sensors that reveal a room thermostat with flat batteries."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock, patch

from freezegun.api import FrozenDateTimeFactory
from pyoverkiz.enums import DataType
from pyoverkiz.models import State
from pytest_homeassistant.common import (
    MockConfigEntry,
    mock_restore_cache_with_extra_data,
)

from homeassistant.core import HomeAssistant, State as HAState
from homeassistant.util import dt as dt_util

from .conftest import SENSOR_URL, build_devices

ERROR_CODE = "sensor.zone_control_error_code"
LAST_CHANGE = "sensor.zone_control_salon_last_temperature_change"


async def setup_with(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: MagicMock,
    **kwargs: object,
) -> MockConfigEntry:
    """Set the integration up with a specific device state."""
    devices = build_devices(**kwargs)
    mock_client.get_devices.return_value = devices
    mock_client.get_setup.return_value.devices = devices
    config_entry.add_to_hass(hass)
    with patch(
        "custom_components.atlantic_zone_control.OverkizClient",
        return_value=mock_client,
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    return config_entry


async def report(hass: HomeAssistant, entry: MockConfigEntry, value: float) -> None:
    """Apply a temperature as the event stream would, then notify listeners."""
    coordinator = entry.runtime_data.coordinator
    coordinator.devices[SENSOR_URL].states["core:TemperatureState"] = State(
        name="core:TemperatureState", type=DataType.FLOAT, value=value
    )
    coordinator.async_update_listeners()
    await hass.async_block_till_done()


async def test_error_code_is_exposed(
    hass: HomeAssistant, config_entry, mock_client: MagicMock
) -> None:
    """211 is what the zone control reported while a thermostat was dead."""
    await setup_with(hass, config_entry, mock_client, error_code=211)

    assert hass.states.get(ERROR_CODE).state == "211"


async def test_error_code_unknown_when_not_reported(
    hass: HomeAssistant, setup_integration
) -> None:
    """No state from the device: unknown, never a made-up 0."""
    assert hass.states.get(ERROR_CODE).state == "unknown"


async def test_last_change_stamped_at_first_reading(
    hass: HomeAssistant, setup_integration, freezer: FrozenDateTimeFactory
) -> None:
    """With nothing to restore, the first reading starts the clock."""
    state = hass.states.get(LAST_CHANGE)

    assert (state.attributes["temperature"], dt_util.parse_datetime(state.state)) == (
        23.4,
        dt_util.utcnow().replace(microsecond=0),
    )


async def test_same_reading_keeps_the_time(
    hass: HomeAssistant, setup_integration, freezer: FrozenDateTimeFactory
) -> None:
    """A repeated value is what a dead thermostat looks like: no new stamp."""
    before = hass.states.get(LAST_CHANGE).state
    freezer.tick(timedelta(hours=3))

    await report(hass, setup_integration, 23.4)

    assert hass.states.get(LAST_CHANGE).state == before


async def test_new_reading_moves_the_time(
    hass: HomeAssistant, setup_integration, freezer: FrozenDateTimeFactory
) -> None:
    """A different value restarts the clock."""
    freezer.tick(timedelta(hours=3))

    await report(hass, setup_integration, 23.5)

    assert dt_util.parse_datetime(
        hass.states.get(LAST_CHANGE).state
    ) == dt_util.utcnow().replace(microsecond=0)


async def test_restart_keeps_a_frozen_reading_old(
    hass: HomeAssistant, config_entry, mock_client: MagicMock
) -> None:
    """Same value as before the restart: the old time stands."""
    frozen_since = dt_util.utcnow() - timedelta(hours=20)
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                HAState(
                    LAST_CHANGE, frozen_since.isoformat(), {"temperature": 23.4}
                ),
                {
                    "native_value": {
                        "__type": "<class 'datetime.datetime'>",
                        "isoformat": frozen_since.isoformat(),
                    },
                    "native_unit_of_measurement": None,
                },
            )
        ],
    )

    await setup_with(hass, config_entry, mock_client, temperature=23.4)

    assert dt_util.parse_datetime(
        hass.states.get(LAST_CHANGE).state
    ) == frozen_since.replace(microsecond=0)


async def test_restart_with_a_new_reading_restarts_the_clock(
    hass: HomeAssistant, config_entry, mock_client: MagicMock
) -> None:
    """The value moved while HA was down: the thermostat is alive."""
    frozen_since = dt_util.utcnow() - timedelta(hours=20)
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                HAState(
                    LAST_CHANGE, frozen_since.isoformat(), {"temperature": 22.0}
                ),
                {
                    "native_value": {
                        "__type": "<class 'datetime.datetime'>",
                        "isoformat": frozen_since.isoformat(),
                    },
                    "native_unit_of_measurement": None,
                },
            )
        ],
    )

    await setup_with(hass, config_entry, mock_client, temperature=23.4)

    state = hass.states.get(LAST_CHANGE)
    assert dt_util.parse_datetime(state.state) > frozen_since
