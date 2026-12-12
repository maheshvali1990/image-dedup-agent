"""Shared high-level workflow used by both the CLI and the agent."""
from __future__ import annotations

import os

from . import grouping, scanner, vision


def default_db(root: str) -> str:
    return os.path.join(os.path.abspath(root), ".dedup_index.db")


def find_unit(con, unit_dir: str, recursive: bool, threshold: int = 6, verify: bool = False, max_pairs: int = 20):
    """Group duplicates inside one unit. Returns (groups, ambiguous_pairs, note)."""
    exact = grouping.exact_groups(con, unit_dir, recursive)
    near, amb = grouping.near_groups(con, threshold, scope=unit_dir, recursive=recursive)
    llm_groups: list[dict] = []
    note = ""
    if verify and amb:
        try:
            results = vision.compare_pairs(con, amb[:max_pairs])
            llm_groups = vision.verified_groups(results, con)
        except vision.NoApiKeyError:
            note = "LLM verification skipped: no GEMINI_API_KEY set"
    # A near group already contains its exact copies; drop exact groups it covers
    # so each file appears in at most one group.
    in_near = {f["path"] for g in near for f in g["files"]}
    exact = [g for g in exact if not any(f["path"] in in_near for f in g["files"])]
    grouped = in_near | {f["path"] for g in exact for f in g["files"]}
    llm_groups = [g for g in llm_groups if not any(f["path"] in grouped for f in g["files"])]
    groups = exact + near + llm_groups
    for g in groups:
        g["root"] = unit_dir
    return groups, amb, note


def run_pipeline(folder: str, threshold: int = 6, verify: bool = False, combined: bool = False, progress=print) -> dict:
    """Scan + group. Default: each image-containing folder is processed separately."""
    root = os.path.abspath(folder)
    if not os.path.isdir(root):
        raise FileNotFoundError(f"Folder not found: {root}")
    db = default_db(root)
    units = [root] if combined else scanner.find_image_dirs(root)
    recursive = combined
    result = {"root": root, "db": db, "units": [], "groups": [], "ambiguous": [], "notes": [], "combined": combined}
    if not units:
        progress(f"No images found under {root}")
        return result

    scanner.connect(db).close()
    for k, unit in enumerate(units, 1):
        name = os.path.relpath(unit, root)
        stats = scanner.scan(unit, db, recursive=recursive)
        con = scanner.connect(db)
        try:
            groups, amb, note = find_unit(con, unit, recursive, threshold, verify)
        finally:
            con.close()
        for g in groups:
            g["gid"] = f"{k}:{g['id']}"
        dups = sum(len(g["files"]) - 1 for g in groups)
        if note and note not in result["notes"]:
            result["notes"].append(note)
        result["units"].append({"dir": unit, "name": name, "images": stats["total"], "groups": len(groups), "duplicates": dups})
        result["groups"].extend(groups)
        result["ambiguous"].extend(amb)
        progress(f"[{k}/{len(units)}] {name}: {stats['total']} images, {len(groups)} groups, {dups} duplicates")
    return result
