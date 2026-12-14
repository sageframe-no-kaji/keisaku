"""The state file: cold facts and judgments, no hot layer, written atomically."""

import json
import stat
import threading
from pathlib import Path

import pytest

from keisaku.models import NOT_PERSISTED, KeisakuProvenance, Link, StateBlock, WorkRecord
from keisaku.statefile import (
    STATE_FILE_VERSION,
    lost_in_rewrite,
    persisted_dump,
    read_state_file,
    read_works,
    state_edit,
    state_file_path,
    write_atomically,
    write_state_file,
    write_state_file_if_changed,
)


def test_state_file_path_is_at_the_root(tmp_path: Path) -> None:
    assert state_file_path(tmp_path) == tmp_path / ".keisaku.json"


def test_read_of_a_missing_file_is_none(tmp_path: Path) -> None:
    assert read_state_file(tmp_path / ".keisaku.json") is None


def test_never_persisted_fields_are_never_written() -> None:
    record = WorkRecord(
        id="x",
        name="X",
        state=StateBlock(stage="dev", next="ship."),
        blocked=False,
        family="f",
        family_role="lead",
        companion_of="parent",
        companion_role="sales",
        status_bucket="in-development",
    )
    assert not set(persisted_dump(record)) & NOT_PERSISTED


def test_an_authored_headline_is_persisted() -> None:
    assert persisted_dump(WorkRecord(id="x", name="X", headline="mine"))["headline"] == "mine"
    assert "headline" not in persisted_dump(WorkRecord(id="x", name="X"))


def test_closeout_flags_are_cut_and_other_contracts_flags_kept() -> None:
    record = WorkRecord(
        id="x",
        name="X",
        provenance=KeisakuProvenance(
            generated_at="t",
            generator_version="1",
            contract_issues=["missing-label: NEXT", "description-empty", "token-missing"],
        ),
    )
    assert persisted_dump(record)["_keisaku"]["contract_issues"] == ["description-empty"]


def test_written_envelope_round_trips(tmp_path: Path) -> None:
    path = tmp_path / ".keisaku.json"
    write_state_file(path, [WorkRecord(id="x", name="X", importance=3)])
    envelope = read_state_file(path)
    assert envelope == {
        "keisaku": STATE_FILE_VERSION,
        "works": [{"id": "x", "name": "X", "importance": 3}],
    }


def test_read_works_drops_a_hand_planted_state() -> None:
    envelope = {
        "keisaku": 1,
        "works": [{"id": "x", "name": "X", "state": {"stage": "kamae"}}, "not a record"],
    }
    assert read_works(envelope) == [{"id": "x", "name": "X"}, "not a record"]
    assert read_works(None) == []


def test_write_if_changed_rewrites_a_file_whose_content_differs(tmp_path: Path) -> None:
    path = tmp_path / ".keisaku.json"
    path.write_text('{"keisaku": 1, "works": [{"id": "x", "name": "Hand"}]}\n', encoding="utf-8")
    records = [WorkRecord(id="x", name="Derived")]
    assert write_state_file_if_changed(path, records) is True  # no _keisaku block on disk
    assert json.loads(path.read_text(encoding="utf-8"))["works"][0]["name"] == "Derived"
    assert write_state_file_if_changed(path, records) is False


def test_write_if_changed_ignores_the_wall_clock(tmp_path: Path) -> None:
    path = tmp_path / ".keisaku.json"

    def record(stamp: str) -> WorkRecord:
        return WorkRecord(
            id="x",
            name="X",
            provenance=KeisakuProvenance(generated_at=stamp, generator_version="1"),
        )

    assert write_state_file_if_changed(path, [record("2026-01-01T00:00:00")]) is True
    assert write_state_file_if_changed(path, [record("2026-02-02T00:00:00")]) is False
    on_disk = read_state_file(path)
    assert on_disk is not None
    assert on_disk["works"][0]["_keisaku"]["generated_at"] == "2026-01-01T00:00:00"


def test_write_if_changed_is_atomic_and_world_readable(tmp_path: Path) -> None:
    path = tmp_path / ".keisaku.json"
    assert write_state_file_if_changed(path, [WorkRecord(id="x", name="X")]) is True
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    assert [p.name for p in tmp_path.iterdir()] == [".keisaku.json"]  # no temp residue


def test_a_failed_atomic_write_leaves_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("keisaku.statefile.os.replace", refuse)
    with pytest.raises(OSError, match="disk full"):
        write_atomically(tmp_path / "out.json", "{}")
    assert list(tmp_path.iterdir()) == []


def test_state_edit_serializes_writers(tmp_path: Path) -> None:
    path = tmp_path / ".keisaku.json"
    order: list[str] = []
    entered = threading.Event()
    release = threading.Event()

    def first() -> None:
        with state_edit(path):
            order.append("first-in")
            entered.set()
            release.wait(5)
            order.append("first-out")

    def second() -> None:
        entered.wait(5)
        with state_edit(path):
            order.append("second-in")

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    entered.wait(5)
    release.set()
    for thread in threads:
        thread.join(5)
    assert order == ["first-in", "first-out", "second-in"]


def test_the_rewrite_comparison_reports_every_kind_of_loss() -> None:
    """`lost_in_rewrite` compares a record as written with a record as the
    model keeps it: keys the model does not carry, and values it carries in
    another shape, at any depth. Here the kept record is built to differ, so
    each branch of the comparison is pinned on its own."""
    written = {
        "id": "x",
        "name": "X",
        "provenance": {"generated_at": "t", "generator_version": "1"},
        "links": [{"label": "a"}, {"label": "b"}],
        "extra": {"shelf": {"row": 2}, "list": [1, 2]},
    }
    kept = WorkRecord(
        id="x",
        name="X",
        provenance=KeisakuProvenance(generated_at="t", generator_version="1"),
        links=[Link(label="a")],
        extra={"shelf": 2, "list": [1]},
    )
    dropped, changed = lost_in_rewrite(written, kept)
    assert dropped == []  # `provenance` is the same key as `_keisaku`
    assert changed == ["links", "extra.shelf", "extra.list"]
    dropped, _ = lost_in_rewrite(
        {"id": "x", "name": "X", "hero": "h"}, WorkRecord(id="x", name="X")
    )
    assert dropped == ["hero"]
