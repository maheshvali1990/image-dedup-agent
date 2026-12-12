# Implementation Plan: Preserve the Better Image in Duplicate Groups

## Overview

Add resolution-first, sharpness-second keeper selection to exact, near, and LLM-confirmed duplicate groups. Keep 3+ member groups safe, preserve interactive tie selection only on move execution, and keep report/move planning consistent.

## Architecture Decisions

- Calculate sharpness once per image during scanning and store it in the in-memory row data. This avoids repeatedly decoding files during keeper selection and report generation.
- Keep `choose_keeper()` pure and deterministic: resolution, sharpness, then existing fallback fields.
- Keep tie prompts outside grouping and report code, at the CLI move boundary.
- Pass an explicit keeper override through report and move planning so the CSV and planned moves use the same selected image.
- Do not change the SQLite schema; unpersisted sharpness can be calculated from image files during scanning and cached only in process records.
- Preserve existing no-delete behavior and `_unique()` collision handling.

## Task List

### Phase 1: Tests and Keeper Foundation
- [ ] Task 1: Add failing tests for sharpness scoring and resolution-first keeper selection.
- [ ] Task 2: Implement sharpness metadata and deterministic keeper ranking.

### Checkpoint: Keeper Foundation
- [ ] Resolution wins over sharpness.
- [ ] Equal-resolution candidates use sharpness.
- [ ] 3+ member groups retain one keeper.
- [ ] Existing tests pass.

### Phase 2: Interactive Tie Selection
- [ ] Task 3: Add pure tie detection and interactive CLI keeper selection.
- [ ] Task 4: Wire selected keeper overrides into reports and move plans.

### Checkpoint: Tie and Move Consistency
- [ ] Tied interactive moves prompt only before application.
- [ ] Report and move plan use the same selected keeper.
- [ ] Scan/report-only and non-interactive runs do not prompt.

### Phase 3: Integration and Verification
- [ ] Task 5: Expand exact, near, and 3+ group integration tests.
- [ ] Task 6: Update CLI/documentation behavior and run the complete suite.

### Checkpoint: Complete
- [ ] `uv run pytest -q` passes.
- [ ] A manual CLI run confirms N-1 moves and keeper selection.
- [ ] No source image deletion or overwrite regression.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Sharpness scoring differs across file formats | Medium | Decoded grayscale Pillow images; bounded resize; finite float fallback |
| Scores stay tied for exact duplicates | Low | Use existing deterministic fallback; prompt interactively |
| Report and move plan choose different keepers | High | Pass one explicit override through both actions |
| Prompt bypass in `--yes`/agent mode | High | Decide open behavior in implementation task; default to no prompt in non-interactive and `--yes` |
| Repeated image reads | Low | Calculate sharpness during scanning, pass result in row dict |

## Open Questions
None. `--yes` and agent chat mode use deterministic tie fallback; interactive `run` prompts for unresolved ties before applying moves.
