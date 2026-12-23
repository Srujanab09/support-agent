import json

import pytest

import gate

RULES = {"min": {"correct": 0.6}, "max": {"errors": 0}, "max_drop": 0.05}


def test_check():
    good = {"correct": 0.8, "errors": 0}
    assert gate.check(good, None, RULES) == []
    assert gate.check(good, {"correct": 0.84}, RULES) == []
    assert "fell from 0.9" in gate.check(good, {"correct": 0.9}, RULES)[0]
    assert "floor" in gate.check({"correct": 0.5, "errors": 0}, None, RULES)[0]
    assert "floor" in gate.check({"correct": None, "errors": 0}, None, RULES)[0]
    assert "most allowed" in gate.check({"correct": 0.8, "errors": 1}, None, RULES)[0]


@pytest.fixture
def reports(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "REPORTS", tmp_path)
    monkeypatch.setattr(gate, "THRESHOLDS", tmp_path / "rules")
    (tmp_path / "rules").write_text(json.dumps(RULES))

    def add(name, correct, finished, fingerprint=None):
        (tmp_path / f"{name}.json").write_text(json.dumps({
            "finished": finished, "fingerprint": fingerprint or gate.fingerprint(),
            "summary": {"correct": correct, "errors": 0}}))
    return add


def test_no_report_is_skipped(reports):
    assert gate.main() == 0


def test_newest_report_is_picked_by_time_not_by_name(reports):
    reports("2026-12-23-10", 0.9, "2026-12-23T18:00:00")
    reports("2026-12-23-9", 0.2, "2026-12-23T17:00:00")
    assert gate.main() == 0


def test_report_older_than_the_code_fails(reports, capsys):
    reports("2026-12-23", 0.9, "2026-12-23T18:00:00", fingerprint="old")
    assert gate.main() == 1 and "run the evals again" in capsys.readouterr().out


def test_fingerprint_changes_with_the_files(tmp_path):
    (tmp_path / "agent").mkdir()
    file = tmp_path / "agent" / "graph.py"
    file.write_text("a")
    first = gate.fingerprint(tmp_path)
    file.write_text("b")
    assert gate.fingerprint(tmp_path) != first
