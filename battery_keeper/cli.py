"""Command-line interface and interactive TUI for battery charge limits."""

from __future__ import annotations

import argparse
import sys

from . import backend
from .backend import BatteryError, BatteryStatus


def _fmt_status(st: BatteryStatus) -> str:
    lines = [f"Battery: {st.name}"]
    if st.capacity is not None:
        lines.append(f"Charge: {st.capacity}% ({st.status or 'unknown'})")
    if st.cycle_count is not None:
        lines.append(f"Cycles: {st.cycle_count}")
    if st.ac_online is not None:
        lines.append(f"AC power: {'connected' if st.ac_online else 'disconnected'}")
    if st.limit is not None:
        state = "on" if st.limit_enabled else "off"
        lines.append(f"Charge limit: {st.limit}% ({state})")
    else:
        lines.append("Charge limit: unsupported / not set")
    return "\n".join(lines)


def cmd_status(_args) -> int:
    try:
        print(_fmt_status(backend.status()))
    except BatteryError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_set(args) -> int:
    if args.percent is None and not (args.on or args.off):
        print(
            "error: nothing to do — give a percent and/or --on/--off",
            file=sys.stderr
        )
        return 2
    try:
        enabled = None
        if args.off:
            enabled = False
        elif args.on:
            enabled = True
        backend.apply(args.percent, enabled)
        print(_fmt_status(backend.status()))
    except BatteryError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_gui(_args) -> int:
    try:
        from . import gui
    except ImportError as e:
        print(f"error: GUI unavailable ({e})", file=sys.stderr)
        return 1
    return gui.main()


def _tui() -> int:
    """Minimal interactive prompt-based UI (no extra dependencies)."""
    try:
        while True:
            st = backend.status()
            print("\n" + _fmt_status(st))
            print("\nCommands: <50-100> set limit | on | off | status | quit")
            try:
                cmd = input("bhk> ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if cmd in ("q", "quit", "exit"):
                return 0
            if cmd in ("s", "status"):
                continue
            try:
                if cmd == "on":
                    backend.set_enabled(True)
                elif cmd == "off":
                    backend.set_enabled(False)
                elif cmd.isdigit():
                    backend.set_limit(int(cmd))
                else:
                    print("unknown command")
            except BatteryError as e:
                print(f"error: {e}")
    except BatteryError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bhk",
        description="Battery health keeper: limit max charge % for better battery health.",
    )
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status", help="show battery status and current limit")

    sp = sub.add_parser("set", help="set charge limit and/or toggle charging")
    sp.add_argument("percent", nargs="?", type=int,
                    help=f"max charge percent ({backend.MIN_LIMIT}-{backend.MAX_LIMIT})")
    sp.add_argument("--on", action="store_true", help="enable charging (charge_behaviour=auto)")
    sp.add_argument("--off", action="store_true", help="disable charging (inhibit-charge)")

    sub.add_parser("gui", help="launch the graphical interface")
    sub.add_parser("tui", help="launch the interactive terminal UI")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "set":
        return cmd_set(args)
    if args.command == "gui":
        return cmd_gui(args)
    if args.command == "tui":
        return _tui()
    # no command: launch TUI when interactive, else print status
    if sys.stdin.isatty():
        return _tui()
    return cmd_status(args)
