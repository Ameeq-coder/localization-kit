# Frontend Backend Contract Cleanup Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove dead frontend/backend API surface and fix the active frontend contract bug in the workspace flow.

**Architecture:** Treat the current frontend workspace as the source of truth, remove backend routes with no current consumer, and patch the active ad-hoc merge path so frontend state stays aligned with persisted backend records.

**Tech Stack:** FastAPI, React, Next.js, TypeScript, Python unittest

---

### Task 1: Remove dead backend routes

**Files:**
- Modify: `backend/routers/users.py`
- Modify: `backend/routers/projects.py`
- Modify: `backend/routers/process.py`
- Modify: `backend/services/project_service.py`

- [ ] Remove route handlers that have no current frontend usage.
- [ ] Remove route-only request models and service helpers that become unused.

### Task 2: Fix the live frontend contract bug

**Files:**
- Modify: `frontend/components/ProjectWorkspace.tsx`
- Modify: `frontend/components/ReviewView.tsx`

- [ ] Ensure ad-hoc merged rows adopt the backend record key returned by `append-csv-row`.
- [ ] Persist manually updated/reprocessed records and merged ad-hoc results back to the backend DB.

### Task 3: Update verification coverage

**Files:**
- Modify: `backend/tests/test_api_integration.py`

- [ ] Replace legacy single-row delete coverage with the supported bulk-delete flow.
- [ ] Keep coverage around upload, fetch, junk/include, and sync intact.
