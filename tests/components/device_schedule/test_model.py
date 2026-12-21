"""Validate schedules before any device write."""

from datetime import datetime

import pytest

from homeassistant.components.device_schedule import Program, ScheduleCapabilities
from homeassistant.components.device_schedule.model import active_slot

FIELDS = {"level": {"1": "Low", "2": "High"}}
DAYS = list(range(1, 8))


def program() -> Program:
    """Return a simple repeating schedule."""
    return {
        "enabled": True,
        "mode": "A",
        "modes": {
            "A": [
                {
                    "days": DAYS,
                    "slots": [[0, 60, {"level": "1"}], [120, 180, {"level": "2"}]],
                }
            ]
        },
    }


def test_limits() -> None:
    """Distinguish physical storage by day, group and program."""
    p = program()
    p["modes"]["B"] = p["modes"]["A"]
    ScheduleCapabilities(step=60, fields=FIELDS, max_total=14).validate(p)
    ScheduleCapabilities(
        step=60, fields=FIELDS, max_total=4, total_scope="program", count_by="group"
    ).validate(p)
    with pytest.raises(ValueError, match="Total"):
        ScheduleCapabilities(
            step=60, fields=FIELDS, max_total=27, total_scope="program"
        ).validate(p)
    with pytest.raises(ValueError, match="Daily"):
        ScheduleCapabilities(step=60, fields=FIELDS, max_per_day=1).validate(p)


def test_timing() -> None:
    """Validate duration, spacing, coverage, alignment and Sunday rollover."""
    p = program()
    ScheduleCapabilities(step=60, fields=FIELDS, min_gap=60).validate(p)
    for limits in (
        {"min_gap": 61},
        {"min_duration": 90},
        {"max_duration": 30},
        {"full_day": True},
    ):
        with pytest.raises(ValueError):
            ScheduleCapabilities(step=60, fields=FIELDS, **limits).validate(p)
    with pytest.raises(ValueError, match="timing"):
        ScheduleCapabilities(step=45, fields=FIELDS).validate(p)
    p["modes"]["A"] = [
        {"days": [1], "slots": [[0, 60, {"level": "1"}]]},
        {"days": [2, 3, 4, 5, 6], "slots": []},
        {"days": [7], "slots": [[86340, 86400, {"level": "1"}]]},
    ]
    with pytest.raises(ValueError, match="gap"):
        ScheduleCapabilities(step=60, fields=FIELDS, min_gap=1).validate(p)


def test_groups() -> None:
    """Respect provider groupings and validate all modes."""
    p = program()
    ScheduleCapabilities(step=60, fields=FIELDS, day_policy="shared").validate(p)
    with pytest.raises(ValueError, match="grouping"):
        ScheduleCapabilities(step=60, fields=FIELDS, day_policy="daily").validate(p)
    fixed = ScheduleCapabilities(
        step=60,
        fields=FIELDS,
        day_policy="fixed",
        fixed_groups=((1, 2, 3, 4, 5), (6, 7)),
    )
    with pytest.raises(ValueError, match="grouping"):
        fixed.validate(p)
    p["modes"]["A"] = [{"days": DAYS[:5], "slots": []}, {"days": DAYS[5:], "slots": []}]
    fixed.validate(p)
    p["modes"]["A"][0]["days"].append(6)
    with pytest.raises(ValueError, match="exactly once"):
        fixed.validate(p)


def test_fields() -> None:
    """Only negotiated fields are writable."""
    p = program()
    multi = ScheduleCapabilities(step=60, fields=FIELDS | {"fan": {"auto": "Auto"}})
    with pytest.raises(ValueError, match="values"):
        multi.validate(p)
    for slot in p["modes"]["A"][0]["slots"]:
        slot[2]["fan"] = "auto"
    multi.validate(p)
    with pytest.raises(ValueError, match="values"):
        ScheduleCapabilities(step=60, fields=FIELDS).validate(p)


def test_boundary() -> None:
    """Start is inclusive and end is exclusive."""
    p = program()
    now = datetime.fromisoformat("2026-01-01T00:00:00+00:00")
    assert active_slot(p, now) == ({"level": "1"}, now.replace(minute=1))
    assert active_slot(p, now.replace(minute=1)) == (None, now.replace(minute=2))
    p["enabled"] = False
    assert active_slot(p, now) == (None, None)
