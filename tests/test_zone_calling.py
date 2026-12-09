"""A zone's demand, inferred from its regulation (fitted on the clim's meter)."""

from custom_components.atlantic_zone_control.climate import zone_calling


def test_short_of_its_start_it_calls() -> None:
    """0.3 °C under its setpoint, a heating zone calls."""
    assert zone_calling(True, 18.7, 19.0, False)


def test_past_its_stop_it_rests() -> None:
    """0.2 °C over its setpoint, it rests."""
    assert not zone_calling(True, 19.2, 19.0, True)


def test_at_its_setpoint_what_it_did_holds() -> None:
    """Between start and stop, the last decision holds (it overshoots)."""
    assert [zone_calling(True, 19.0, 19.0, p) for p in (True, False)] == [True, False]


def test_cooling_is_the_mirror() -> None:
    """Cooling calls above its setpoint, rests under it."""
    assert zone_calling(False, 26.8, 26.5, False)
    assert not zone_calling(False, 26.3, 26.5, True)


def test_unread_it_calls_as_before() -> None:
    """Without a reading, the system's mode is all there is."""
    assert zone_calling(True, None, 19.0, None)
