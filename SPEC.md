# Spec: Preserve the Better Image in Duplicate Groups

## Objective

Improve duplicate handling so that a 2-or-more duplicate group keeps the highest-quality image before any duplicates are moved or reported.

The result must:
- preserve each duplicate group's better copy;
- support exact, near, and LLM-confirmed duplicate groups;
- handle groups containing 3 or more files;
- keep resolution as the primary quality criterion;
- use image sharpness as a tie-breaker for equal-resolution images;
- prompt the user if resolution and sharpness remain tied.

Success means a group with multiple files produces exactly one keeper and N-1 duplicate paths, regardless of which files appear first or which duplicate kind detected the group.

## Assumptions

1. The primary keeper rule remains pixel resolution: width multiplied by height.
2. For images with equal resolution, calculate a deterministic sharpness score from the same decoded image content.
3. Exact and near-duplicate groups use the improved rule. LLM-confirmed groups do too.
4. If resolution and sharpness are tied, the CLI prompts the user to choose the keeper immediately before moving.
5. The report is written before the move prompt and identifies the selected keeper.
6. Existing `--combined` and per-folder grouping behavior is unchanged.
7. No image is deleted. All non-keepers continue to move under `_duplicates/<group_id>/`.
8. The sharpness score is informational; it does not replace the resolution-first rule.

## Tech Stack

- Python 3.11+
- Pillow for image decoding and sharpness scoring
- Existing SQLite index for duplicate metadata
- Existing pytest suite
- No new runtime dependency is required

## Commands

```powershell
uv sync
uv run pytest -q
uv run pytest -q tests/test_pipeline.py tests/test_run.py
uv run dedup run "D:\Photos"
uv run dedup run "D:\Photos" --no-move
uv run dedup run "D:\Photos" --yes
```

## Project Structure

```text
src/dedup/
  actions.py       Duplicate report generation and move planning
  cli.py           Interactive confirmation and command flags
  grouping.py      Duplicate grouping and keeper selection
  scanner.py       Image metadata extraction and SQLite index
tests/
  test_pipeline.py Keeper and move behavior tests
  test_run.py      CLI and pipeline integration tests
```

## Code Style

Keeper selection should remain a deterministic pure function except for explicit tie prompting at the CLI boundary:

```python
def choose_keeper(group: dict) -> dict:
    candidates = sorted(
        group["files"],
        key=lambda file: (
            -(file["width"] or 0) * (file["height"] or 0),
            -(file["sharpness"] or 0),
            file["path"].casefold(),
        ),
    )
    return candidates[0]
```

Conventions:
- use descriptive variable names;
- keep SQLite and file I/O outside pure grouping decisions;
- do not delete or silently overwrite files;
- preserve existing snake_case naming and type hints;
- add focused tests instead of restating implementation constants.

## Sharpness Rule

For each image, decode it with Pillow, apply EXIF orientation, convert to grayscale, resize for bounded/consistent scoring, and calculate the variance of Laplacian edge energy:

1. Convert to grayscale.
2. Apply a Laplacian edge-detection kernel.
3. Calculate the variance of the filtered pixel values.
4. Store or return `sharpness` as a finite float.
5. If decoding or scoring fails, use `sharpness = 0`.

This is a fallback-quality heuristic, not a guarantee of subjective preference. Resolution still wins before sharpness.

## Tie Handling

Resolution and sharpness define the candidate set:

1. Select all files with the highest width*height.
2. Among those, select all files with the highest sharpness.
3. If one file remains, select it automatically.
4. If more than one file remains, prompt only in the interactive move path before applying moves.
5. The prompt must show a numbered list of tied full paths and ask the user to choose one.
6. The chosen file becomes the keeper for both the report and move plan.
7. A scan/report-only run must not prompt.
8. A non-interactive move run must not prompt and must preserve existing deterministic behavior for the unresolved tie.

For unresolved ties in non-interactive runs, use the existing fallback order:
- largest file size;
- oldest modification time;
- shortest path;
- path lexicographic order.

## Testing Strategy

Framework: pytest.

Test locations:
- `tests/test_pipeline.py` for grouping, keeper selection, and move behavior;
- `tests/test_run.py` for CLI/report behavior and interactive prompts.

Required coverage:
- highest-resolution file remains the keeper when a group has 3 or more files;
- equal-resolution files use sharpness as a tie-breaker;
- exact and near groups each follow the same keeper selection;
- LLM-confirmed groups follow the same selection;
- no file is moved if it is the keeper;
- exactly N-1 files are planned for a group of N files;
- scan/report-only mode never prompts;
- interactive unresolved ties prompt and the chosen keeper is used consistently in the report and move plan;
- non-interactive tie handling uses the deterministic fallback;
- moved files never overwrite existing `_duplicates` paths.

Use synthetic images for resolution and sharpness tests. Do not rely on external image fixtures or network access.

## Boundaries

- **Always:**
  - run `uv run pytest -q` before completion;
  - keep non-keeper moves in `_duplicates`;
  - preserve the user-selected keeper in both CSV report and move plan;
  - handle 3+ file groups as N-1 duplicate moves;
  - remain offline by default.
- **Ask first:**
  - adding dependencies;
  - changing the SQLite schema;
  - changing CLI flags or default prompt behavior.
- **Never:**
  - delete source images;
  - overwrite an existing file in `_duplicates`;
  - silently choose a tied keeper in interactive move mode;
  - remove or weaken existing tests.

## Success Criteria

- Every duplicate group retains exactly one keeper.
- A higher-resolution file wins even if it has a lower sharpness score.
- Among equal-resolution candidates, the highest sharpness score wins.
- Unresolved interactive ties stop before applying moves and let the user choose a keeper.
- Scan/report-only commands do not prompt.
- Non-interactive runs remain deterministic and safe.
- The report and planned moves agree on one keeper for every group.
- The full test suite passes.

## Open Questions

1. Should `--yes` bypass interactive tie prompts, or should unresolved ties still prompt before applying moves? The spec proposes that interactive tie prompts occur in any move mode while `--yes` is for bulk-confirming the move after a keeper is selected.
2. How should tie prompts behave in the agent chat mode? The spec assumes the same interactive, one-keeper-per-tied-group behavior unless the agent tool has an explicit keeper-selection API.
