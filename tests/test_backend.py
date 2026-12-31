"""Tests for battery_keeper.backend using a fake sysfs tree."""

from __future__ import annotations

import pytest

from battery_keeper import backend
from battery_keeper.backend import BatteryError


def _write(path, content: str) -> None:
    path.write_text(content)


@pytest.fixture
def sysfs(tmp_path, monkeypatch):
    """Fake /sys/class/power_supply with one battery and one AC adapter."""
    root = tmp_path / "power_supply"
    bat = root / "BAT0"
    bat.mkdir(parents=True)
    _write(bat / "type", "Battery\n")
    _write(bat / "present", "1\n")
    _write(bat / "capacity", "80\n")
    _write(bat / "status", "Discharging\n")
    _write(bat / "cycle_count", "120\n")
    _write(bat / "charge_control_end_threshold", "85\n")
    _write(bat / "charge_behaviour", "[auto] conserve\n")

    ac = root / "ADP1"
    ac.mkdir()
    _write(ac / "type", "Mains\n")
    _write(ac / "online", "1\n")

    monkeypatch.setattr(backend, "SYSFS", root)
    return root


@pytest.fixture
def captured_writes(monkeypatch):
    """Replace _syswrite_many with a recorder."""
    calls = []

    def fake(writes):
        calls.append(list(writes))

    monkeypatch.setattr(backend, "_syswrite_many", fake)
    return calls


class TestFindBattery:
    def test_finds_battery(self, sysfs):
        assert backend.find_battery().name == "BAT0"

    def test_no_battery_raises(self, tmp_path, monkeypatch):
        root = tmp_path / "power_supply"
        root.mkdir()
        monkeypatch.setattr(backend, "SYSFS", root)
        with pytest.raises(BatteryError, match="no battery"):
            backend.find_battery()

    def test_missing_sysfs_raises(self, tmp_path, monkeypatch):
        monkeypatch.setattr(backend, "SYSFS", tmp_path / "nonexistent")
        with pytest.raises(BatteryError, match="not found"):
            backend.find_battery()


class TestStatus:
    def test_full_status(self, sysfs):
        st = backend.status()
        assert st.name == "BAT0"
        assert st.present is True
        assert st.capacity == 80
        assert st.status == "Discharging"
        assert st.cycle_count == 120
        assert st.ac_online is True
        assert st.limit == 85
        assert st.limit_enabled is True
        assert st.threshold_attrs == ["charge_control_end_threshold"]
        assert st.supports_limit is True

    def test_inhibit_charge_disables(self, sysfs):
        _write(sysfs / "BAT0" / "charge_behaviour", "conserve [inhibit-charge]\n")
        st = backend.status()
        assert st.limit_enabled is False

    def test_missing_optional_files(self, sysfs):
        (sysfs / "BAT0" / "cycle_count").unlink()
        st = backend.status()
        assert st.cycle_count is None

    def test_no_ac_adapter(self, sysfs):
        import shutil
        shutil.rmtree(sysfs / "ADP1")
        assert backend.status().ac_online is None


class TestSetLimit:
    def test_writes_clamped_value(self, sysfs, captured_writes):
        backend.set_limit(90)
        assert captured_writes == [
            [(sysfs / "BAT0" / "charge_control_end_threshold", "90")]
        ]

    def test_clamps_below_min(self, sysfs, captured_writes):
        backend.set_limit(10)
        assert captured_writes[0][0][1] == str(backend.MIN_LIMIT)

    def test_clamps_above_max(self, sysfs, captured_writes):
        backend.set_limit(200)
        assert captured_writes[0][0][1] == str(backend.MAX_LIMIT)

    def test_writes_all_threshold_attrs(self, sysfs, captured_writes):
        _write(sysfs / "BAT0" / "charge_stop_threshold", "85\n")
        backend.set_limit(75)
        written = {p.name: v for p, v in captured_writes[0]}
        assert written == {
            "charge_control_end_threshold": "75",
            "charge_stop_threshold": "75",
        }

    def test_no_threshold_attrs_raises(self, sysfs, captured_writes):
        (sysfs / "BAT0" / "charge_control_end_threshold").unlink()
        with pytest.raises(BatteryError, match="threshold"):
            backend.set_limit(80)
        assert captured_writes == []


class TestSetEnabled:
    def test_disable_writes_inhibit(self, sysfs, captured_writes):
        backend.set_enabled(False)
        assert captured_writes == [
            [(sysfs / "BAT0" / "charge_behaviour", "inhibit-charge")]
        ]

    def test_enable_writes_auto(self, sysfs, captured_writes):
        backend.set_enabled(True)
        assert captured_writes[0][0][1] == "auto"

    def test_no_behaviour_attr_raises(self, sysfs, captured_writes):
        (sysfs / "BAT0" / "charge_behaviour").unlink()
        with pytest.raises(BatteryError, match="charge_behaviour"):
            backend.set_enabled(False)


class TestApply:
    def test_limit_and_enabled_in_one_call(self, sysfs, captured_writes):
        backend.apply(70, False)
        assert len(captured_writes) == 1
        written = {p.name: v for p, v in captured_writes[0]}
        assert written == {
            "charge_behaviour": "inhibit-charge",
            "charge_control_end_threshold": "70",
        }

    def test_limit_only(self, sysfs, captured_writes):
        backend.apply(60, None)
        written = {p.name: v for p, v in captured_writes[0]}
        assert written == {"charge_control_end_threshold": "60"}

    def test_enabled_only(self, sysfs, captured_writes):
        backend.apply(None, True)
        written = {p.name: v for p, v in captured_writes[0]}
        assert written == {"charge_behaviour": "auto"}

    def test_no_args_is_noop(self, sysfs, captured_writes):
        backend.apply(None, None)
        assert captured_writes == []

    def test_apply_validates_before_writing(self, sysfs, captured_writes):
        (sysfs / "BAT0" / "charge_behaviour").unlink()
        with pytest.raises(BatteryError):
            backend.apply(50, False)
        assert captured_writes == []


class TestClamp:
    @pytest.mark.parametrize("value,expected", [
        (0, backend.MIN_LIMIT),
        (50, 50),
        (85, 85),
        (100, 100),
        (150, backend.MAX_LIMIT),
    ])
    def test_clamp(self, value, expected):
        assert backend._clamp(value) == expected


class TestChargeFullIgnored:
    def test_charge_full_not_treated_as_threshold(self, sysfs, captured_writes):
        (sysfs / "BAT0" / "charge_control_end_threshold").unlink()
        _write(sysfs / "BAT0" / "charge_full", "4500000\n")
        st = backend.status()
        assert st.threshold_attrs == []
        assert st.limit is None
        with pytest.raises(BatteryError, match="threshold"):
            backend.set_limit(80)
        assert captured_writes == []


class TestSyswriteValidation:
    @pytest.mark.parametrize("path_str,expected", [
        ("/sys/class/power_supply/BAT0/charge_control_end_threshold", True),
        ("/sys/class/power_supply/BAT1/charge_stop_threshold", True),
        ("/sys/class/power_supply/BAT0/charge_behaviour", True),
        ("/sys/class/power_supply/BAT0/charge_full", False),
        ("/sys/class/power_supply/BAT0/uevent", False),
        ("/sys/class/power_supply/../../etc/passwd", False),
        ("/sys/class/power_supply/../charge_control_end_threshold", False),
        ("/sys/class/power_supply/BAT0/sub/charge_control_end_threshold", False),
        ("sys/class/power_supply/BAT0/charge_control_end_threshold", False),
        ("/tmp/BAT0/charge_control_end_threshold", False),
    ])
    def test_is_allowed_path(self, path_str, expected):
        from pathlib import Path

        from battery_keeper import _syswrite

        assert _syswrite._is_allowed_path(Path(path_str)) is expected

    def test_main_refuses_disallowed_path(self, monkeypatch, capsys):
        import sys

        from battery_keeper import _syswrite

        monkeypatch.setattr(
            sys, "argv",
            ["_syswrite.py", "/sys/class/power_supply/../../etc/passwd", "x"],
        )
        rc = _syswrite.main()
        assert rc == 2
        assert "refusing" in capsys.readouterr().err
