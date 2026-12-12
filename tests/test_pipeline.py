import os
import sqlite3
from PIL import Image, ImageDraw

from helpers import build, names
from dedup import actions, core, grouping, scanner, vision


def test_keeper_resolution_wins_then_sharpness(tmp_path):
    low_resolution = tmp_path / "low.png"
    sharp_low = tmp_path / "sharp-low.png"
    blurry_high = tmp_path / "blurry-high.png"

    Image.new("RGB", (100, 100), "white").save(low_resolution)

    sharp = Image.new("RGB", (200, 200), "white")
    draw = ImageDraw.Draw(sharp)
    for x in range(0, 200, 10):
        draw.line((x, 0, x, 200), fill="black", width=2)
    sharp.save(sharp_low)

    blurry = Image.new("RGB", (200, 200), "black")
    for y in range(200):
        color = 128 + (y % 2)
        ImageDraw.Draw(blurry).line((0, y, 200, y), fill=(color, color, color))
    blurry.save(blurry_high)

    group = {
        "files": [
            {"path": str(low_resolution), "size": 100, "mtime": 1, "width": 100, "height": 100, "sharpness": 1000},
            {"path": str(sharp_low), "size": 300, "mtime": 2, "width": 200, "height": 200, "sharpness": 100},
            {"path": str(blurry_high), "size": 200, "mtime": 3, "width": 200, "height": 200, "sharpness": 10},
        ],
    }

    assert grouping.choose_keeper(group)["path"] == str(sharp_low)


def test_equal_resolution_group_keeps_one_of_three():
    group = {
        "files": [
            {"path": "a.png", "size": 300, "mtime": 1, "width": 300, "height": 200, "sharpness": 10},
            {"path": "b.png", "size": 200, "mtime": 2, "width": 300, "height": 200, "sharpness": 50},
            {"path": "c.png", "size": 100, "mtime": 3, "width": 300, "height": 200, "sharpness": 20},
        ],
    }

    assert grouping.choose_keeper(group)["path"] == "b.png"


def test_tied_keepers_are_resolved_only_at_resolution_and_sharpness():
    group = {
        "files": [
            {"path": "a.png", "size": 300, "mtime": 1, "width": 300, "height": 200, "sharpness": 50},
            {"path": "b.png", "size": 200, "mtime": 2, "width": 300, "height": 200, "sharpness": 50},
            {"path": "c.png", "size": 100, "mtime": 3, "width": 300, "height": 200, "sharpness": 20},
        ],
    }

    assert {file["path"] for file in grouping.tied_keepers(group)} == {"a.png", "b.png"}


def test_llm_confirmed_group_includes_sharpness(tmp_path):
    sharp = tmp_path / "sharp.png"
    blurry = tmp_path / "blurry.png"

    sharp_image = Image.new("RGB", (300, 200), "white")
    draw = ImageDraw.Draw(sharp_image)
    for x in range(0, 300, 10):
        draw.line((x, 0, x, 200), fill="black", width=2)
    sharp_image.save(sharp)
    Image.new("RGB", (300, 200), "gray").save(blurry)

    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE images (path TEXT, size INT, mtime REAL, sha256 TEXT, "
        "phash TEXT, dhash TEXT, width INT, height INT, error TEXT)"
    )
    for path in (sharp, blurry):
        stat = path.stat()
        con.execute(
            "INSERT INTO images VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (str(path), stat.st_size, stat.st_mtime, None, None, None, 300, 200, None),
        )

    groups = vision.verified_groups(
        [{"a": str(sharp), "b": str(blurry), "same": True, "distance": 8}],
        con,
    )

    assert all(file["sharpness"] > 0 for file in groups[0]["files"])
    assert grouping.choose_keeper(groups[0])["path"] == str(sharp)
    con.close()


def test_sharpness_cache_uses_file_metadata(tmp_path):
    path = tmp_path / "image.png"
    Image.new("RGB", (100, 100), "gray").save(path)
    gray = path.stat()
    gray_score = grouping.image_sharpness(str(path), gray.st_size, gray.st_mtime)

    sharp = Image.new("RGB", (100, 100), "white")
    draw = ImageDraw.Draw(sharp)
    for x in range(0, 100, 10):
        draw.line((x, 0, x, 100), fill="black", width=2)
    sharp.save(path)
    changed = path.stat()
    changed_score = grouping.image_sharpness(str(path), changed.st_size, changed.st_mtime)

    assert changed_score > gray_score


def test_report_and_move_override_the_same_keeper(tmp_path):
    group = {
        "id": "N1",
        "gid": "1:N1",
        "kind": "near",
        "distance": 3,
        "root": str(tmp_path),
        "files": [
            {"path": str(tmp_path / "a.png"), "size": 300, "mtime": 1, "width": 300, "height": 200, "sharpness": 10},
            {"path": str(tmp_path / "b.png"), "size": 200, "mtime": 2, "width": 300, "height": 200, "sharpness": 50},
        ],
    }
    keeper_overrides = {"1:N1": str(tmp_path / "a.png")}

    report = tmp_path / "report.csv"
    actions.write_report([group], str(report), base=str(tmp_path), keeper_overrides=keeper_overrides)
    plan = actions.move_duplicates([group], str(tmp_path), dry_run=True, keeper_overrides=keeper_overrides)

    assert len(plan) == 1
    assert plan[0][0] == str(tmp_path / "b.png")
    assert 'a.png' in report.read_text(encoding="utf-8")


def test_single_folder_pipeline(tmp_path):
    root = build(tmp_path / "imgs")
    db = str(tmp_path / "idx.db")

    s = scanner.scan(str(root), db)
    assert s["total"] == 5 and s["new_or_changed"] == 5 and s["errors"] == 0
    assert scanner.scan(str(root), db)["new_or_changed"] == 0

    con = scanner.connect(db)
    ex = grouping.exact_groups(con)
    assert names(ex) == [{"orig.png", "copy.png"}]
    near, _ = grouping.near_groups(con, 6)
    assert len(near) == 1
    assert {"small.png", "recomp.jpg"} <= names(near)[0]
    assert "other.png" not in names(near)[0]
    con.close()

    res = core.run_pipeline(str(root), combined=True, progress=lambda *_: None)
    groups = res["groups"]
    paths = [f["path"] for g in groups for f in g["files"]]
    assert len(paths) == len(set(paths)) == 4  # each file in one group; exact merged into near
    keeper = grouping.choose_keeper(groups[0])
    assert (keeper["width"], keeper["height"]) == (400, 300)
    assert os.path.basename(keeper["path"]) != "small.png"

    assert actions.move_duplicates(groups, str(root), dry_run=True)
    assert not (root / "_duplicates").exists()
    actions.move_duplicates(groups, str(root), dry_run=False)
    assert (root / "_duplicates").exists()
    assert not (root / "small.png").exists()
    assert (root / "other.png").exists()
