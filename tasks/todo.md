# Implementation Tasks

## Task 1: Add failing keeper and sharpness tests

**Description:** Add focused synthetic-image tests covering resolution precedence, sharpness tie-breaking, unresolved ties, and 3+ member groups.

**Acceptance criteria:**
- [x] A higher-resolution file wins over a sharper lower-resolution file.
- [x] Equal-resolution files use higher sharpness.
- [x] A group of 3+ files retains exactly one keeper.
- [x] The tests fail before implementation.

**Verification:**
- [x] `uv run pytest -q tests/test_pipeline.py`

**Dependencies:** None

**Files likely touched:**
- `tests/test_pipeline.py`

**Estimated scope:** Small

---

## Task 2: Implement sharpness metadata and keeper ranking

**Description:** Compute bounded Laplacian-variance sharpness during scanning and include it in ranking metadata. Update `choose_keeper()` so resolution dominates sharpness and existing fallbacks resolve remaining ties.

**Acceptance criteria:**
- [x] Sharpness is finite or zero on decode failure.
- [x] Resolution remains the primary key.
- [x] Sharpness breaks equal-resolution ties.
- [x] Existing size, mtime, and path fallbacks remain deterministic.

**Verification:**
- [x] `uv run pytest -q tests/test_pipeline.py`

**Dependencies:** Task 1

**Files likely touched:**
- `src/dedup/scanner.py`
- `src/dedup/grouping.py`
- `tests/test_pipeline.py`

**Estimated scope:** Medium

---

## Task 3: Add pure tie detection and interactive selection

**Description:** Identify candidates tied on resolution and sharpness, then prompt for a keeper only in interactive move execution.

**Acceptance criteria:**
- [x] Tie detection identifies only unresolved resolution-and-sharpness ties.
- [x] Interactive moves show numbered full paths.
- [x] Invalid choices prompt again or cancel safely.
- [x] Report-only and non-interactive paths never prompt.

**Verification:**
- [x] `uv run pytest -q tests/test_run.py`

**Dependencies:** Task 2

**Files likely touched:**
- `src/dedup/cli.py`
- `tests/test_run.py`

**Estimated scope:** Medium

---

## Task 4: Wire keeper overrides into report and move planning

**Description:** Use the same selected keeper in CSV generation and duplicate move planning, including per-group overrides.

**Acceptance criteria:**
- [x] `write_report()` and `move_duplicates()` accept/use a consistent keeper override.
- [x] No keeper file is reported or planned as a duplicate.
- [x] Exactly N-1 paths are planned for an N-file group.

**Verification:**
- [x] `uv run pytest -q tests/test_pipeline.py tests/test_run.py`

**Dependencies:** Task 3

**Files likely touched:**
- `src/dedup/actions.py`
- `src/dedup/cli.py`
- `tests/test_pipeline.py`
- `tests/test_run.py`

**Estimated scope:** Medium

---

## Task 5: Expand exact, near, and multi-copy integration coverage

**Description:** Prove the complete pipeline handles exact, near, and 3+ member groups with one keeper and N-1 moves.

**Acceptance criteria:**
- [x] Exact groups use the same selection behavior.
- [x] Near groups use the same selection behavior.
- [x] LLM-confirmed groups use the same selection behavior.
- [x] Cross-folder and per-folder behavior remain unchanged.

**Verification:**
- [x] `uv run pytest -q`

**Dependencies:** Task 4

**Files likely touched:**
- `tests/test_pipeline.py`
- `tests/test_run.py`

**Estimated scope:** Small

---

## Task 6: Document and verify the final behavior

**Description:** Update README and run the complete test suite plus focused manual CLI checks.

**Acceptance criteria:**
- [x] README explains resolution-first and sharpness tie-breaker selection.
- [x] Interactive tie behavior is documented.
- [x] Full test suite passes.
- [x] No source file is deleted or overwritten.

**Verification:**
- [x] `uv run pytest -q`
- [ ] `uv run dedup run <fixture-folder> --no-move`

**Dependencies:** Task 5

**Files likely touched:**
- `README.md`

**Estimated scope:** Small

## Checkpoints

- [x] After Tasks 1-2: keeper foundation passes focused tests.
- [x] After Tasks 3-4: report/move keeper consistency passes.
- [x] After Tasks 5-6: full suite passes and documentation is current.
