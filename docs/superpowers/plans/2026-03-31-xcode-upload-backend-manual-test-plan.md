# Xcode Upload Backend Manual Testing Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an isolated manual backend test harness for the Xcode upload -> DB persist -> fetch flow and use it to identify defects in the current implementation.

**Architecture:** Build zipped Xcode fixtures in a helper module and run them through the real FastAPI API against a temp SQLite database. Keep must-pass validation separate from diagnostic risk probes so the output distinguishes regressions from known weaknesses.

**Tech Stack:** Python, FastAPI `TestClient`, SQLite/libsql, existing backend services and schema helpers

---

### Task 1: Add the written manual-testing artifacts

**Files:**
- Create: `docs/superpowers/specs/2026-03-31-xcode-upload-backend-manual-test-design.md`
- Create: `docs/superpowers/plans/2026-03-31-xcode-upload-backend-manual-test-plan.md`
- Create: `backend/manual_tests/README.md`

- [ ] Step 1: Write the scope, approach, and case matrix for backend-only manual validation.
- [ ] Step 2: Save the run guide beside the new manual harness files.

### Task 2: Add fixture-building helpers

**Files:**
- Create: `backend/manual_tests/xcode_fixture_builder.py`

- [ ] Step 1: Add helpers to build `Localizable.strings` content while preserving duplicate entries.
- [ ] Step 2: Add helpers to build tiny Swift files and zipped Xcode-style archives.
- [ ] Step 3: Keep helpers generic so each case can define only the files it needs.

### Task 3: Add the manual runner

**Files:**
- Create: `backend/manual_tests/run_xcode_upload_flow.py`

- [ ] Step 1: Add a temp-DB harness that boots the real FastAPI app against a local SQLite file.
- [ ] Step 2: Add API helpers for project creation, Xcode upload, fetch, and junk/include actions.
- [ ] Step 3: Add direct DB inspection helpers for project metadata, records, and translations.
- [ ] Step 4: Implement must-pass cases for happy path, fallback, precedence, re-import, stale cleanup, metadata, and state decoration.
- [ ] Step 5: Implement diagnostic cases for deep nesting and multiple localization files per language.
- [ ] Step 6: Print a readable summary that separates validation failures from diagnostic findings.

### Task 4: Run the harness and review the code path

**Files:**
- Review: `backend/services/xcode_import_service.py`
- Review: `backend/services/project_service.py`
- Review: `backend/storage/turso_store.py`
- Run: `python3 backend/manual_tests/run_xcode_upload_flow.py`

- [ ] Step 1: Run the manual harness against a temp DB and capture the observed outcomes.
- [ ] Step 2: Compare diagnostic outcomes with the current code to identify concrete bug locations.
- [ ] Step 3: Summarize must-fix issues and lower-risk limitations for follow-up implementation.
