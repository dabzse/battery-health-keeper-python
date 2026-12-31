"""PyInstaller entry point: python -m battery_keeper equivalent."""

import sys

if sys.argv[1:2] == ["--internal-write"]:
    # Elevated sysfs writer used by pkexec in frozen (PyInstaller) builds.
    from battery_keeper._syswrite import main as _syswrite_main

    sys.argv = [sys.argv[0]] + sys.argv[2:]
    raise SystemExit(_syswrite_main())

from battery_keeper.cli import main

raise SystemExit(main())
