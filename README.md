# battery-health-keeper-python

Simple Python CLI/TUI + GUI to limit the battery max charge percentage,
for better battery health. Portable builds are available for Linux,
Windows and macOS — note that actual charge-limit control requires a
Linux kernel exposing the relevant sysfs attributes (see below).

![Battery Health Keeper GUI](docs/screenshot.png)

## Requirements

- Linux with a battery exposing `charge_control_end_threshold` /
  `charge_stop_threshold` (or similar) and `charge_behaviour` in sysfs
- `pkexec` for privilege escalation on writes (polkit authentication prompt)
- Python 3.10+; GUI uses tkinter (stdlib)

## Usage

```bash
# interactive terminal UI (also the default when run with no arguments)
python3 -m battery_keeper            # or: python3 -m battery_keeper tui

# one-shot commands
python3 -m battery_keeper status
python3 -m battery_keeper set 85     # set max charge to 85%
python3 -m battery_keeper set --off  # inhibit charging entirely
python3 -m battery_keeper set --on   # re-enable (charge_behaviour=auto)
python3 -m battery_keeper set 90 --on

# graphical interface
python3 -m battery_keeper gui
```

Defaults: limit range 50–100%, default 85%.

## How it works

- Reads `/sys/class/power_supply/*/type` to find the battery.
- Writes `charge_control_end_threshold` (and legacy `charge_stop_threshold`
  when present) to set the charge cap.
- Writes `charge_behaviour` = `auto` / `inhibit-charge` to toggle charging.
- Writes require root; when not root, a single `pkexec` call batches all
  writes so you get one authentication prompt.

## Licence

MIT
