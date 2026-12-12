import csv
import os

from helpers import build_parent, names
from dedup import cli, core, scanner


def quiet(*_):
    pass


def test_per_folder_does_not_cross_folders(tmp_path):
    parent = tmp_path / "parent"
    build_parent(parent)

    assert cli.main(["run", str(parent), "--no-move"]) == 0
    report = parent / "dedup_report.csv"
    assert report.exists()
    rows = list(csv.DictReader(open(report, encoding="utf-8")))
    assert rows and "folder" in rows[0]
    assert {r["folder"] for r in rows} == {"A", "B"}

    res = core.run_pipeline(str(parent), progress=quiet)
    assert len(res["units"]) == 2
    for g in res["groups"]:
        folders = {os.path.dirname(f["path"]) for f in g["files"]}
        assert len(folders) == 1  # no group spans A and B
    assert not any("x.png" in n and "orig.png" in n for n in names(res["groups"]))


def test_rerun_is_incremental_and_scoped(tmp_path):
    parent = tmp_path / "parent"
    build_parent(parent)
    core.run_pipeline(str(parent), progress=quiet)
    db = core.default_db(str(parent))
    # per-folder rescans must not delete other folders' rows
    assert scanner.scan(str(parent / "A"), db, recursive=False)["removed"] == 0
    assert scanner.scan(str(parent / "B"), db, recursive=False)["removed"] == 0
    assert scanner.scan(str(parent / "A"), db, recursive=False)["new_or_changed"] == 0
    con = scanner.connect(db)
    assert con.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 8
    con.close()


def test_combined_finds_cross_folder(tmp_path):
    parent = tmp_path / "parent"
    build_parent(parent)
    assert cli.main(["run", str(parent), "--combined", "--no-move"]) == 0
    res = core.run_pipeline(str(parent), combined=True, progress=quiet)
    assert any({"orig.png", "x.png"} <= n for n in names(res["groups"]))


def test_prompt_then_yes_moves(tmp_path, monkeypatch):
    parent = tmp_path / "parent"
    a, b = build_parent(parent)

    monkeypatch.setattr(cli, "_is_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    assert cli.main(["run", str(parent)]) == 0
    assert not (a / "_duplicates").exists()

    assert cli.main(["run", str(parent), "--yes"]) == 0
    assert (a / "_duplicates").exists() and (b / "_duplicates").exists()
    assert (a / "other.png").exists()
    assert (b / "x.png").exists()  # cross-folder copy untouched in per-folder mode


def test_non_tty_skips_prompt(tmp_path, monkeypatch):
    parent = tmp_path / "parent"
    a, _ = build_parent(parent)
    monkeypatch.setattr(cli, "_is_interactive", lambda: False)

    def boom(*_):
        raise AssertionError("should not prompt")

    monkeypatch.setattr("builtins.input", boom)
    assert cli.main(["run", str(parent)]) == 0
    assert not (a / "_duplicates").exists()


def test_verify_without_key_does_not_fail(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    parent = tmp_path / "parent"
    build_parent(parent)
    assert cli.main(["run", str(parent), "--verify", "--no-move"]) == 0


def test_interactive_tie_selection_returns_exact_keeper(monkeypatch):
    group = {
        "id": "N1",
        "gid": "1:N1",
        "files": [
            {"path": "a.png", "size": 100, "mtime": 1, "width": 300, "height": 200, "sharpness": 50},
            {"path": "b.png", "size": 200, "mtime": 2, "width": 300, "height": 200, "sharpness": 50},
        ],
    }
    answers = iter(["invalid", "2"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))

    overrides = cli._select_tied_keepers([group])

    assert overrides == {"1:N1": "b.png"}
