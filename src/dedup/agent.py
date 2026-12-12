"""Gemini function-calling agent. Tools return compact summaries to save tokens."""
from __future__ import annotations

import os

from . import actions, core, grouping, scanner, vision

SYSTEM_PROMPT = """You help the user find and clean up duplicate images.
By default each image folder under the given parent folder is processed separately, one by one;
use combined=true only if the user wants duplicates found across folders.
Be concise. Tools return summaries, so prefer get_duplicate_summary before drilling into groups.
Call verify_ambiguous only when the summary reports ambiguous pairs.
NEVER call move_duplicates with confirm=true unless the user has explicitly confirmed after seeing a dry run.
Files are never deleted; duplicates are moved to a _duplicates folder next to the originals."""


class Session:
    root: str = ""
    db: str = ""
    groups: list[dict] = []
    ambiguous: list[dict] = []
    threshold: int = 6


S = Session()


def _short(p: str) -> str:
    return os.path.relpath(p, S.root) if S.root else p


def scan_folder(path: str = "") -> dict:
    """List the folders that contain images under the path (no hashing). Returns counts only."""
    S.root = os.path.abspath(path or S.root)
    S.db = core.default_db(S.root)
    dirs = scanner.find_image_dirs(S.root)
    return {"root": S.root, "folders_with_images": len(dirs), "examples": [_short(d) for d in dirs[:5]]}


def get_duplicate_summary(threshold: int = 6, combined: bool = False) -> dict:
    """Scan and group duplicates (per folder by default). Returns counts, per-folder stats and top 5 groups."""
    S.threshold = threshold
    res = core.run_pipeline(S.root, threshold, combined=combined, progress=lambda *_: None)
    S.groups, S.ambiguous = res["groups"], res["ambiguous"]
    top = sorted(S.groups, key=lambda g: -len(g["files"]))[:5]
    return {
        "folders_scanned": len(res["units"]),
        "images": sum(u["images"] for u in res["units"]),
        "exact_groups": sum(g["kind"] == "exact" for g in S.groups),
        "near_groups": sum(g["kind"] == "near" for g in S.groups),
        "ambiguous_pairs": len(S.ambiguous),
        "removable_files": sum(len(g["files"]) - 1 for g in S.groups),
        "folders_with_duplicates": [
            {"folder": u["name"], "groups": u["groups"], "duplicates": u["duplicates"]}
            for u in res["units"]
            if u["duplicates"]
        ][:10],
        "top_groups": [
            {"id": g["gid"], "kind": g["kind"], "count": len(g["files"]), "files": [_short(f["path"]) for f in g["files"][:5]]}
            for g in top
        ],
    }


def get_group(group_id: str) -> dict:
    """Details for one group id (e.g. 1:E1, 3:N2): files, resolution, size, and the file that would be kept."""
    for g in S.groups:
        if g["gid"] == group_id:
            keep = grouping.choose_keeper(g)
            return {
                "id": g["gid"],
                "kind": g["kind"],
                "distance": g["distance"],
                "keep": _short(keep["path"]),
                "files": [
                    {"path": _short(f["path"]), "res": f"{f['width']}x{f['height']}", "bytes": f["size"]}
                    for f in g["files"][:20]
                ],
            }
    return {"error": f"unknown group {group_id}"}


def verify_ambiguous(max_pairs: int = 20) -> dict:
    """Ask the vision model about ambiguous pairs (thumbnails only, cached). Adds confirmed pairs as groups."""
    if not S.ambiguous:
        return {"checked": 0, "note": "no ambiguous pairs"}
    con = scanner.connect(S.db)
    try:
        results = vision.compare_pairs(con, S.ambiguous[:max_pairs])
        new = vision.verified_groups(results, con, start_index=sum(g["kind"] == "llm" for g in S.groups) + 1)
        grouped = {f["path"] for g in S.groups for f in g["files"]}
        new = [g for g in new if not any(f["path"] in grouped for f in g["files"])]
        for g in new:
            g["gid"] = g["id"]
            g["root"] = os.path.commonpath([f["path"] for f in g["files"]])
            if os.path.isfile(g["root"]):
                g["root"] = os.path.dirname(g["root"])
        S.groups.extend(new)
    finally:
        con.close()
    return {"checked": len(results), "same": sum(r["same"] for r in results), "new_groups": [g["gid"] for g in new]}


def export_report(out_csv: str = "") -> dict:
    """Write a CSV report of keep/duplicate pairs (default: <folder>/dedup_report.csv)."""
    out = out_csv or os.path.join(S.root, "dedup_report.csv")
    return {"csv": os.path.abspath(out), "rows": actions.write_report(S.groups, out, base=S.root)}


def move_duplicates(confirm: bool = False) -> dict:
    """Move non-keeper files into _duplicates folders. Dry-run unless confirm=True. Never deletes."""
    plan = actions.move_duplicates(S.groups, S.root, dry_run=not confirm)
    return {
        "applied": confirm,
        "count": len(plan),
        "examples": [(_short(a), _short(b)) for a, b in plan[:5]],
    }


TOOLS = [scan_folder, get_duplicate_summary, get_group, verify_ambiguous, export_report, move_duplicates]


def run(folder: str) -> None:
    from google import genai
    from google.genai import types

    S.root = os.path.abspath(folder)
    S.db = core.default_db(S.root)
    client = genai.Client(api_key=vision.get_api_key())
    chat = client.chats.create(
        model=os.environ.get("GEMINI_MODEL", vision.DEFAULT_MODEL),
        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, tools=TOOLS),
    )
    print(f"Duplicate-image agent for {S.root}. Type 'exit' to quit.")
    while True:
        try:
            msg = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if msg.lower() in {"exit", "quit"}:
            break
        if msg:
            print("agent>", chat.send_message(msg).text)
