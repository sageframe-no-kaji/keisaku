"""keisaku's clock: the computer's time unless `KEISAKU_NOW` fixes it, and
every stamp and age reading that one clock."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from conftest import make_project
from keisaku import clock
from keisaku.manifest import MANIFEST_FILENAME, load_manifest
from keisaku.refresh import refresh_all
from keisaku.statefile import state_file_path
from keisaku.status_projection import compose_status, status_envelope


def test_unset_reads_the_computers_clock() -> None:
    before = datetime.now().replace(microsecond=0)
    read = clock.now()
    assert before <= read <= datetime.now()
    assert clock.today() in (before.date(), datetime.now().date())


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_value_reads_the_computers_clock(
    monkeypatch: pytest.MonkeyPatch, blank: str
) -> None:
    monkeypatch.setenv(clock.NOW_ENV, blank)
    assert abs(clock.now() - datetime.now()) < timedelta(seconds=5)


def test_a_set_value_fixes_now_today_and_the_stamp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(clock.NOW_ENV, " 2026-11-20T09:30:00 ")
    assert clock.now() == datetime(2026, 11, 20, 9, 30)
    assert clock.today() == date(2026, 11, 20)
    assert clock.stamp() == "2026-11-20T09:30:00"


def test_a_date_alone_is_midnight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(clock.NOW_ENV, "2026-11-20")
    assert clock.stamp() == "2026-11-20T00:00:00"


def test_a_value_with_a_zone_keeps_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(clock.NOW_ENV, "2026-11-20T09:30:00+00:00")
    assert clock.stamp() == "2026-11-20T09:30:00+00:00"


@pytest.mark.parametrize("bad", ["yesterday", "2026-13-01T00:00:00", "1700000000"])
def test_a_value_that_is_not_a_date_time_is_refused(
    monkeypatch: pytest.MonkeyPatch, bad: str
) -> None:
    monkeypatch.setenv(clock.NOW_ENV, bad)
    with pytest.raises(ValueError, match=f"KEISAKU_NOW must be an ISO 8601 date-time.*{bad}"):
        clock.now()


def test_a_fixed_clock_makes_the_state_file_and_the_ages_repeatable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_project(tmp_path, "lantern")
    manifest_file = tmp_path / MANIFEST_FILENAME
    manifest_file.write_text("version: 1\nprojects:\n  - path: lantern\n", encoding="utf-8")
    manifest = load_manifest(manifest_file)
    later = date.today() + timedelta(days=40)
    monkeypatch.setenv(clock.NOW_ENV, f"{later.isoformat()}T08:00:00")

    refresh_all(manifest)
    written = state_file_path(tmp_path / "lantern").read_bytes()
    provenance = json.loads(written)["works"][0]["_keisaku"]
    assert provenance["generated_at"] == f"{later.isoformat()}T08:00:00"

    state_file_path(tmp_path / "lantern").unlink()
    refresh_all(manifest)
    assert state_file_path(tmp_path / "lantern").read_bytes() == written

    envelope = status_envelope(compose_status(manifest))
    assert envelope["generated_at"] == f"{later.isoformat()}T08:00:00"
    (row,) = envelope["works"]
    assert row["age_days"] == 40  # the fixture's state memory was written today
