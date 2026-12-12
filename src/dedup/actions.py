"""Reporting and (safe) file moving. Nothing is ever deleted."""
from __future__ import annotations

import csv
import os
import shutil

from .grouping import choose_keeper


def write_report(
    groups: list[dict],
    out_csv: str,
    base: str | None = None,
    keeper_overrides: dict[str, str] | None = None,
) -> int:
    rows = 0
    os.makedirs(os.path.dirname(os.path.abspath(out_csv)), exist_ok=True)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["folder", "group_id", "kind", "keep", "duplicate", "distance"])
        for g in groups:
            group_id = g.get("gid", g["id"])
            keep_path = (keeper_overrides or {}).get(group_id)
            keep = next(
                (file for file in g["files"] if file["path"] == keep_path),
                choose_keeper(g),
            )
            unit = g.get("root", base or "")
            folder = os.path.relpath(unit, base) if base and unit else unit
            for file in g["files"]:
                if file["path"] != keep["path"]:
                    w.writerow([folder, g.get("gid", g["id"]), g["kind"], keep["path"], file["path"], g["distance"]])
                    rows += 1
    return rows


def _unique(dest_dir: str, name: str) -> str:
    base, ext = os.path.splitext(name)
    cand = os.path.join(dest_dir, name)
    i = 1
    while os.path.exists(cand):
        cand = os.path.join(dest_dir, f"{base}_{i}{ext}")
        i += 1
    return cand


def move_duplicates(
    groups: list[dict],
    root: str,
    dry_run: bool = True,
    keeper_overrides: dict[str, str] | None = None,
) -> list[tuple[str, str]]:
    """Move non-keepers into <group root>/_duplicates/<group_id>/. Returns (src, dst) plan."""
    plan: list[tuple[str, str]] = []
    moved: set[str] = set()
    for g in groups:
        group_id = g.get("gid", g["id"])
        keep_path = (keeper_overrides or {}).get(group_id)
        keep = next(
            (file for file in g["files"] if file["path"] == keep_path),
            choose_keeper(g),
        )
        dest_dir = os.path.join(g.get("root", root), "_duplicates", g["id"])
        for file in g["files"]:
            src = file["path"]
            if src == keep["path"] or src in moved:
                continue
            moved.add(src)
            dst = _unique(dest_dir, os.path.basename(src))
            plan.append((src, dst))
            if not dry_run:
                os.makedirs(dest_dir, exist_ok=True)
                shutil.move(src, dst)
    return plan
