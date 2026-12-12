import os

from helpers import build, names
from dedup import actions, core, grouping, scanner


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
