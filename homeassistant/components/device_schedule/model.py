"""Weekly programs owned by a schedule provider."""

from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Literal

type Program = dict[str, Any]
type ControlAccess = Literal["none", "read", "read_write"]
DAY = 86400
WEEK = 7 * DAY


@dataclass(frozen=True, kw_only=True, slots=True)
class ScheduleCapabilities:
    """Limits shared by every mode. Durations are in seconds."""

    step: int
    fields: dict[str, dict[str, str]]
    enabled_access: ControlAccess = "none"
    mode_access: ControlAccess = "none"
    day_policy: Literal["flexible", "shared", "daily", "fixed"] = "flexible"
    fixed_groups: tuple[tuple[int, ...], ...] = ()
    max_per_day: int | None = None
    max_total: int | None = None
    count_by: Literal["day", "group"] = "day"
    total_scope: Literal["mode", "program"] = "mode"
    min_duration: int = 1
    max_duration: int = DAY
    min_gap: int = 0
    full_day: bool = False
    allow_overlap: bool = False

    def __post_init__(self) -> None:
        """Reject contradictory capabilities before registration."""
        if (
            any(
                type(n) is not int
                for n in (self.step, self.min_duration, self.max_duration, self.min_gap)
            )
            or not 1 <= self.step <= DAY
            or not 1 <= self.min_duration <= self.max_duration <= DAY
            or not 0 <= self.min_gap <= WEEK
            or type(self.full_day) is not bool
            or self.enabled_access not in ("none", "read", "read_write")
            or self.mode_access not in ("none", "read", "read_write")
            or type(self.allow_overlap) is not bool
            or any(
                n is not None and (type(n) is not int or n < 1)
                for n in (self.max_per_day, self.max_total)
            )
            or self.count_by not in ("day", "group")
            or (self.day_policy == "daily" and self.count_by != "day")
            or self.total_scope not in ("mode", "program")
            or self.day_policy not in ("flexible", "shared", "daily", "fixed")
            or bool(self.fixed_groups) != (self.day_policy == "fixed")
            or ((self.full_day or self.allow_overlap) and self.min_gap)
        ):
            raise ValueError("Invalid schedule capabilities")
        if not self.fields or any(
            not isinstance(key, str)
            or not key
            or not choices
            or not isinstance(choices, dict)
            or not all(
                isinstance(s, str) and s for pair in choices.items() for s in pair
            )
            for key, choices in self.fields.items()
        ):
            raise ValueError("Declare at least one choice for each field")

    def grouped_program(self, program: Program, *, from_device: bool) -> Program:
        """Validate a readback or edit and return the canonical user-facing week."""
        if self.day_policy != "daily":
            self.validate(program)
            return deepcopy(program)

        # A provider reports seven days. Edits may use any partition of them.
        validator = self if from_device else replace(self, day_policy="flexible")
        validator.validate(program)
        return _convert_weeks(program, expand=False)

    def device_program(self, program: Program) -> Program:
        """Prepare a validated edit for the integration, isolating mutable values."""
        if self.day_policy == "daily":
            return _convert_weeks(program, expand=True)
        return deepcopy(program)

    def validate(self, program: Program) -> None:
        """Validate all modes including the shared memory budget."""
        keys = {"groups"} if self.mode_access == "none" else {"mode", "modes"}
        if self.enabled_access != "none":
            keys.add("enabled")
        if not isinstance(program, dict) or set(program) != keys:
            raise ValueError("Program fields do not match device capabilities")
        if "enabled" in program and type(program["enabled"]) is not bool:
            raise ValueError("Invalid enabled state")
        if "groups" in program:
            if not isinstance(program["groups"], list):
                raise ValueError("Invalid groups")
            used = self._validate_week(program["groups"])
            if self.max_total is not None and used > self.max_total:
                raise ValueError("Total slot limit exceeded")
            return
        if (
            not isinstance(program["modes"], dict)
            or not isinstance(program["mode"], str)
            or program["mode"] not in program["modes"]
        ):
            raise ValueError("Invalid active mode")
        total = 0
        for name, groups in program["modes"].items():
            if (
                not isinstance(name, str)
                or not name.strip()
                or not isinstance(groups, list)
            ):
                raise ValueError("Invalid mode")
            used = self._validate_week(groups)
            total = total + used if self.total_scope == "program" else used
            if self.max_total is not None and total > self.max_total:
                raise ValueError("Total slot limit exceeded")

    def _validate_week(self, groups: list[dict[str, Any]]) -> int:
        """Check the partition and cyclic spacing, including Sunday to Monday."""
        remaining = set(range(1, 8))
        total = 0
        intervals: list[tuple[int, int]] = []
        for group in groups:
            if not isinstance(group, dict) or set(group) != {"days", "slots"}:
                raise ValueError("Invalid group")
            days, slots = group["days"], group["slots"]
            if not isinstance(days, list) or not days or not isinstance(slots, list):
                raise ValueError("Invalid days or slots")
            for day in days:
                if type(day) is not int or day not in remaining:
                    raise ValueError("Each day must occur exactly once")
                remaining.remove(day)
            if self.max_per_day is not None and len(slots) > self.max_per_day:
                raise ValueError("Daily slot limit exceeded")
            total += len(slots) * (len(days) if self.count_by == "day" else 1)
            last = 0
            previous_start = 0
            for slot in slots:
                if not isinstance(slot, list) or len(slot) != 3:
                    raise ValueError("Invalid slot")
                start, end, values = slot
                if (
                    type(start) is not int
                    or type(end) is not int
                    or not previous_start <= start < end <= DAY
                    or (not self.allow_overlap and start < last)
                    or start % self.step
                    or (end != DAY and end % self.step)
                    or not self.min_duration <= end - start <= self.max_duration
                    or (self.full_day and start > last)
                ):
                    raise ValueError("Invalid slot timing or duration")
                if (
                    not isinstance(values, dict)
                    or values.keys() != self.fields.keys()
                    or any(
                        not isinstance(v, str) or v not in self.fields[k]
                        for k, v in values.items()
                    )
                ):
                    raise ValueError("Unsupported slot values")
                intervals.extend(
                    ((day - 1) * DAY + start, (day - 1) * DAY + end) for day in days
                )
                previous_start = start
                last = max(last, end)
            if self.full_day and last != DAY:
                raise ValueError("Full day coverage required")
        if (
            remaining
            or (self.day_policy == "shared" and len(groups) != 1)
            or (self.day_policy == "daily" and len(groups) != 7)
            or (
                self.day_policy == "fixed"
                and sorted(sorted(g["days"]) for g in groups)
                != sorted(sorted(ds) for ds in self.fixed_groups)
            )
        ):
            raise ValueError("Incorrect weekday grouping")
        if intervals and self.min_gap:
            intervals.sort()
            for index, (start, _) in enumerate(intervals):
                if (
                    start + (WEEK if not index else 0) - intervals[index - 1][1]
                    < self.min_gap
                ):
                    raise ValueError("Minimum gap required")
        return total


def _convert_weeks(program: Program, *, expand: bool) -> Program:
    """Split or merge identical days independently in each validated week."""

    def convert(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
        daily = {day: group["slots"] for group in groups for day in group["days"]}
        result: list[dict[str, Any]] = []
        for day in range(1, 8):
            slots = daily[day]
            if not expand:
                match = next((g for g in result if g["slots"] == slots), None)
                if match is not None:
                    match["days"].append(day)
                    continue
            result.append({"days": [day], "slots": deepcopy(slots)})
        return result

    if "groups" in program:
        return program | {"groups": convert(program["groups"])}
    return program | {
        "modes": {mode: convert(groups) for mode, groups in program["modes"].items()}
    }


def active_slot(
    program: Program, now: datetime
) -> tuple[dict[str, str] | None, datetime | None]:
    """Preview the last matching slot in start order and the next boundary."""
    if program.get("enabled") is False:
        return None, None
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    current = None
    upcoming = None
    groups = (
        program["groups"] if "groups" in program else program["modes"][program["mode"]]
    )
    for group in groups:
        for day in group["days"]:
            base = midnight + timedelta(days=(day - now.isoweekday()) % 7)
            for start, end, values in group["slots"]:
                begin = base + timedelta(seconds=start)
                finish = base + timedelta(seconds=end)
                if begin <= now < finish:
                    current = values
                for boundary in (begin, finish):
                    if boundary <= now:
                        boundary += timedelta(days=7)
                    if upcoming is None or boundary < upcoming:
                        upcoming = boundary
    return current, upcoming
