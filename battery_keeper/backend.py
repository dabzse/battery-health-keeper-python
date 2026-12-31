"""
Sysfs backend for battery charge-limit control.

Reads are done directly; writes need root and are escalated via pkexec
when not already running as root.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SYSFS = Path("/sys/class/power_supply")

MIN_LIMIT = 50
MAX_LIMIT = 100
DEFAULT_LIMIT = 85

# Preferred first: the standard kernel charge-control attribute, then the
# legacy driver-specific ones. All existing ones are written to stay in sync.
_THRESHOLD_ATTRS = (
    "charge_control_end_threshold",
    "charge_stop_threshold",
)
_BEHAVIOUR_ATTR = "charge_behaviour"


class BatteryError(Exception):
    pass


@dataclass
class BatteryStatus:
    name: str
    present: bool
    capacity: int | None          # current charge %
    status: str | None            # Charging / Discharging / Full / ...
    cycle_count: int | None       # charge cycles, if exposed
    ac_online: bool | None
    limit: int | None             # configured max charge %
    limit_enabled: bool           # charging allowed at all
    threshold_attrs: list[str]    # threshold sysfs attrs that exist
    behaviour_attrs: list[str]    # behaviour sysfs attrs that exist

    @property
    def supports_limit(self) -> bool:
        return bool(self.threshold_attrs) or bool(self.behaviour_attrs)


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError as e:
        raise BatteryError(f"cannot read {path}: {e}") from e


def _read_int(path: Path) -> int | None:
    try:
        return int(_read(path))
    except (BatteryError, ValueError):
        return None


def find_battery() -> Path:
    """Return the sysfs directory of the (first) battery, or raise."""
    if sys.platform != "linux":
        raise BatteryError("battery charge limits are only supported on Linux")
    if not SYSFS.is_dir():
        raise BatteryError("/sys/class/power_supply not found")
    batteries = []
    for d in SYSFS.iterdir():
        try:
            if _read(d / "type") == "Battery":
                batteries.append(d)
        except BatteryError:
            continue
    if not batteries:
        raise BatteryError("no battery found in /sys/class/power_supply")
    return min(batteries)


def _ac_online() -> bool | None:
    for d in SYSFS.iterdir():
        try:
            if _read(d / "type") == "Mains":
                return _read_int(d / "online") == 1
        except BatteryError:
            continue
    return None


def status() -> BatteryStatus:
    bat = find_battery()

    limit: int | None = None
    threshold_attrs = [a for a in _THRESHOLD_ATTRS if (bat / a).exists()]
    for attr in threshold_attrs:
        v = _read_int(bat / attr)
        if v is not None:
            limit = v
            break

    behaviour_attrs = [a for a in (_BEHAVIOUR_ATTR,) if (bat / a).exists()]
    limit_enabled = True
    for attr in behaviour_attrs:
        cur = _read(bat / attr)
        m = re.search(r"\[([^\]]+)\]", cur)
        if m and m.group(1) == "inhibit-charge":
            limit_enabled = False
        break  # one behaviour attr is enough for the flag

    return BatteryStatus(
        name=bat.name,
        present=_read_int(bat / "present") != 0,
        capacity=_read_int(bat / "capacity"),
        status=_read(bat / "status") if (bat / "status").exists() else None,
        cycle_count=_read_int(bat / "cycle_count") if (bat / "cycle_count").exists() else None,
        ac_online=_ac_online(),
        limit=limit,
        limit_enabled=limit_enabled,
        threshold_attrs=threshold_attrs,
        behaviour_attrs=behaviour_attrs,
    )


def _syswrite_many(writes: list[tuple[Path, str]]) -> None:
    """
    Write (path, value) pairs to sysfs, escalating via pkexec if needed.

    All writes are batched into a single pkexec invocation so the user gets
    at most one authentication prompt per apply.
    """
    if os.geteuid() == 0:
        for path, value in writes:
            path.write_text(value + "\n")
        return
    if getattr(sys, "frozen", False):
        # Frozen binary: re-exec ourselves with a hidden flag (see __main__.py)
        # because sys.executable is not a Python interpreter.
        cmd = ["pkexec", sys.executable, "--internal-write"]
    else:
        helper = Path(__file__).with_name("_syswrite.py")
        cmd = ["pkexec", sys.executable, str(helper)]
    for path, value in writes:
        cmd += [str(path), value]
    res = subprocess.run(cmd, check=False)
    if res.returncode != 0:
        targets = ", ".join(str(p) for p, _ in writes)
        raise BatteryError(f"write failed (pkexec exit {res.returncode}): {targets}")


def _clamp(pct: int) -> int:
    return max(MIN_LIMIT, min(MAX_LIMIT, pct))


def set_limit(pct: int) -> None:
    """Set the max charge percentage (50-100)."""
    bat = find_battery()
    attrs = [a for a in _THRESHOLD_ATTRS if (bat / a).exists()]
    if not attrs:
        raise BatteryError("battery does not expose a charge threshold attribute")
    pct = _clamp(pct)
    _syswrite_many([(bat / attr, str(pct)) for attr in attrs])


def set_enabled(enabled: bool) -> None:
    """Enable (auto) or disable (inhibit-charge) battery charging."""
    bat = find_battery()
    attrs = [a for a in (_BEHAVIOUR_ATTR,) if (bat / a).exists()]
    if not attrs:
        raise BatteryError("battery does not expose charge_behaviour")
    value = "auto" if enabled else "inhibit-charge"
    _syswrite_many([(bat / attr, value) for attr in attrs])


def apply(limit_pct: int | None, enabled: bool | None) -> None:
    """Apply a limit and/or enabled flag in a single pkexec call."""
    bat = find_battery()
    writes: list[tuple[Path, str]] = []

    if enabled is not None:
        attrs = [a for a in (_BEHAVIOUR_ATTR,) if (bat / a).exists()]
        if not attrs:
            raise BatteryError("battery does not expose charge_behaviour")
        value = "auto" if enabled else "inhibit-charge"
        writes += [(bat / a, value) for a in attrs]

    if limit_pct is not None:
        attrs = [a for a in _THRESHOLD_ATTRS if (bat / a).exists()]
        if not attrs:
            raise BatteryError("battery does not expose a charge threshold attribute")
        pct = _clamp(limit_pct)
        writes += [(bat / a, str(pct)) for a in attrs]

    if not writes:
        return
    _syswrite_many(writes)
