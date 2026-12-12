"""Command line interface."""
from __future__ import annotations

import argparse
import os
import sys

from . import actions, core, scanner
from .grouping import tied_keepers
from .vision import NoApiKeyError


def _summary(res: dict) -> None:
    groups = res["groups"]
    print()
    print(f"Folders scanned: {len(res['units'])} | Images: {sum(u['images'] for u in res['units'])}")
    print(
        f"Exact groups: {sum(g['kind'] == 'exact' for g in groups)} | "
        f"Near groups: {sum(g['kind'] == 'near' for g in groups)} | "
        f"LLM-confirmed: {sum(g['kind'] == 'llm' for g in groups)} | "
        f"Ambiguous pairs: {len(res['ambiguous'])}"
    )
    print(f"Duplicate files that could be moved: {sum(len(g['files']) - 1 for g in groups)}")
    for n in res["notes"]:
        print(f"note: {n}")


def _is_interactive() -> bool:
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except Exception:  # noqa: BLE001
        return False


def _select_tied_keepers(groups: list[dict]) -> dict[str, str] | None:
    overrides: dict[str, str] = {}
    for group in groups:
        tied = tied_keepers(group)
        if len(tied) < 2:
            continue
        group_id = group.get("gid", group["id"])
        print(f"\nResolution and sharpness tie for duplicate group {group_id}:")
        for index, file in enumerate(tied, 1):
            print(f"  {index}. {file['path']}")
        while True:
            try:
                answer = input("Choose keeper by number: ").strip()
            except EOFError:
                return None
            if answer.isdigit():
                choice = int(answer)
                if 1 <= choice <= len(tied):
                    overrides[group_id] = tied[choice - 1]["path"]
                    break
            print("Invalid choice. Enter a number from the list.")
    return overrides


def run_cmd(a, move: bool, ask: bool, apply: bool) -> int:
    res = core.run_pipeline(a.folder, a.threshold, verify=a.verify, combined=a.combined)
    root = res["root"]
    groups = res["groups"]
    _summary(res)

    report = a.report if getattr(a, "report", None) else os.path.join(root, "dedup_report.csv")
    n = actions.write_report(groups, report, base=root)
    print(f"Report: {os.path.abspath(report)} ({n} rows)")

    if not move or not groups:
        if not groups:
            print("No duplicates found.")
        return 0

    plan = actions.move_duplicates(groups, root, dry_run=True)
    print(f"\nPlanned moves ({len(plan)}):")
    for src, dst in plan[:20]:
        print(f"  {src}\n    -> {dst}")
    if len(plan) > 20:
        print(f"  ... {len(plan) - 20} more (see the report)")

    if not apply:
        if ask and not _is_interactive():
            print("\nNon-interactive terminal detected (e.g. PowerShell ISE); skipping prompt.")
        elif ask:
            sys.stdout.flush()
            try:
                ans = input(f"\nMove {len(plan)} duplicate(s) into _duplicates folders? [y/N] ").strip().lower()
            except EOFError:
                ans = ""
            apply = ans in {"y", "yes"}
        if not apply:
            print("Nothing moved (dry run). Re-run with --yes to apply.")
            return 0
    keeper_overrides: dict[str, str] = {}
    if ask and apply and _is_interactive():
        selected = _select_tied_keepers(groups)
        if selected is None:
            print("Nothing moved (keeper selection cancelled).")
            return 0
        keeper_overrides = selected
        if keeper_overrides:
            n = actions.write_report(groups, report, base=root, keeper_overrides=keeper_overrides)
            print(f"Report: {os.path.abspath(report)} ({n} rows)")
            plan = actions.move_duplicates(
                groups,
                root,
                dry_run=True,
                keeper_overrides=keeper_overrides,
            )
    actions.move_duplicates(
        groups,
        root,
        dry_run=False,
        keeper_overrides=keeper_overrides,
    )
    print(f"Moved {len(plan)} file(s) into _duplicates folders. Nothing was deleted.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dedup", description="Find duplicate and near-duplicate images.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, with_report=True):
        p.add_argument("folder")
        p.add_argument("--threshold", type=int, default=6, help="max perceptual-hash distance (lower = stricter)")
        p.add_argument("--combined", action="store_true", help="compare across all subfolders instead of per folder")
        p.add_argument("--verify", action="store_true", help="use the LLM on ambiguous pairs")
        if with_report:
            p.add_argument("--report", help="CSV path (default: <folder>/dedup_report.csv)")

    p = sub.add_parser("run", help="scan, report, and (after confirmation) move duplicates")
    common(p)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--yes", action="store_true", help="move duplicates without asking")
    g.add_argument("--no-move", action="store_true", help="only scan and write the report")

    p = sub.add_parser("find", help="scan and write the report only (same as run --no-move)")
    common(p)

    p = sub.add_parser("move", help="dry-run list of moves; --apply to do it")
    common(p)
    p.add_argument("--apply", action="store_true")

    p = sub.add_parser("scan", help="index a folder only")
    p.add_argument("folder")
    p.add_argument("--db")

    p = sub.add_parser("agent", help="interactive Gemini agent")
    p.add_argument("folder")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "run":
            return run_cmd(a, move=not a.no_move, ask=not a.yes, apply=a.yes)
        if a.cmd == "find":
            return run_cmd(a, move=False, ask=False, apply=False)
        if a.cmd == "move":
            return run_cmd(a, move=True, ask=False, apply=a.apply)
        if a.cmd == "scan":
            print(scanner.scan(a.folder, a.db or core.default_db(a.folder)))
        elif a.cmd == "agent":
            from . import agent

            agent.run(a.folder)
    except NoApiKeyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
