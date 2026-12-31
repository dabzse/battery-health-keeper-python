#!/usr/bin/env python3

"""
Minimal sysfs writer invoked with elevated privileges (via pkexec).

Usage: _syswrite.py <path> <value> [<path> <value> ...]
All paths must live under /sys/class/power_supply/.
"""
import sys
from pathlib import Path

ALLOWED_PREFIX = "/sys/class/power_supply/"
ALLOWED_PARTS = ("/", "sys", "class", "power_supply")
ALLOWED_ATTRS = frozenset({
    "charge_control_end_threshold",
    "charge_stop_threshold",
    "charge_behaviour",
})


def _is_allowed_path(path: Path) -> bool:
    if not path.is_absolute():
        return False
    parts = path.parts
    if len(parts) != 6 or parts[:4] != ALLOWED_PARTS:
        return False
    device, attr = parts[4], parts[5]
    if device in ("", ".", "..") or attr not in ALLOWED_ATTRS:
        return False
    return not path.is_symlink()


def main() -> int:
    args = sys.argv[1:]
    if not args or len(args) % 2 != 0:
        print(
            "usage: _syswrite.py <path> <value> [<path> <value> ...]",
            file=sys.stderr
        )
        return 2
    for i in range(0, len(args), 2):
        path = Path(args[i])
        if not _is_allowed_path(path):
            print(
                f"refusing to write disallowed sysfs path: {path}",
                file=sys.stderr
            )
            return 2
    for i in range(0, len(args), 2):
        Path(args[i]).write_text(args[i + 1] + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
