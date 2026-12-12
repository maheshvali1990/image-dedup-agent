# Image Dedup Agent

Finds exact and near-duplicate images, **using code for the heavy lifting and an LLM only for the few unclear cases**. The LLM is optional; everything except `--verify` and `agent` works offline.

## One command

```powershell
uv run dedup run "D:\Photos"
```

This does everything in one go: scan every folder → find duplicates → write a CSV report → show the planned moves → ask `Move N duplicate(s) into _duplicates folders? [y/N]`.

**Parent folder with many subfolders:** by default each folder that contains images is processed **separately, one by one** (progress is printed per folder), and duplicates are only looked for *within* a folder. Use `--combined` to compare images across all subfolders instead.

| Flag | Meaning |
|---|---|
| `--yes` | move duplicates without asking |
| `--no-move` | scan and write the report only |
| `--combined` | find duplicates across subfolders (one big pool) |
| `--threshold N` | similarity strictness, default 6 (lower = stricter) |
| `--verify` | check ambiguous pairs with Gemini (needs `GEMINI_API_KEY`; skipped with a warning if missing) |
| `--report PATH` | CSV location |

Shortcuts: `find` = `run --no-move`; `move` = dry-run list (`--apply` to do it); `scan` = index only; `agent` = chat mode.

## Output locations

- Report: `<folder>\dedup_report.csv` (columns: folder, group_id, kind, keep, duplicate, distance), always written.
- Duplicates: moved to `_duplicates\<group>\` next to their originals. Nothing is ever deleted.
- Cache: `<folder>\.dedup_index.db` (unchanged files are not re-hashed).

## Pipeline (cheapest first)

| Stage | Finds | Tool | Tokens |
|---|---|---|---|
| 1. Scan + SHA-256 | Byte-identical copies | `hashlib` | 0 |
| 2. Perceptual hash + BK-tree | Resized / recompressed / lightly edited copies | `imagehash` | 0 |
| 3. LLM check (optional) | Ambiguous pairs (distance 7-12) | Gemini, 256px thumbnails, batched | small |

## Token-saving design

- Images only go to the LLM when ambiguous, as ≤256px JPEG thumbnails, 4 pairs per request, JSON-only replies, verdicts cached.
- Agent tools return counts and the top 5 groups, never full file lists.
- "Which copy to keep" is a deterministic rule (highest resolution, then sharpness, then largest file, then oldest, then shortest path). If resolution and sharpness remain tied, interactive move confirmation asks you to choose the keeper. Report-only and non-interactive runs use the deterministic fallback.

## Setup

```powershell
uv sync
$env:GEMINI_API_KEY = "your-key"     # only for --verify and the agent
```

## Agent (chat) mode

```powershell
uv run dedup agent "D:\Photos"
```
Ask it to scan, summarize, show a group, verify ambiguous pairs, export the report, or move duplicates (it always dry-runs first).

## Tests

```powershell
uv run pytest -q
```
