# Local-First Storage With Manual Remote Push Sync Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the app use a local database by default and add a manual frontend action that pushes local source-of-truth data to an optional remote Turso database.

**Architecture:** Normal runtime reads and writes stay on a single local store. A dedicated sync service opens both local and remote stores and upserts product tables into the remote database in dependency order. The frontend triggers sync manually and displays result status.

**Tech Stack:** Python, FastAPI, libsql/sqlite, React, Next.js, TypeScript, unittest/pytest-style backend tests

---

### Task 1: Add config coverage for local-first storage

**Files:**
- Modify: `backend/storage/turso_store.py`
- Test: `backend/tests/test_turso_store.py`

- [ ] **Step 1: Write the failing test**

```python
def test_store_uses_local_db_path_env_by_default(self) -> None:
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest backend.tests.test_turso_store.TursoStoreTests.test_store_uses_local_db_path_env_by_default -v`
Expected: FAIL because the local-first env behavior does not exist yet.

- [ ] **Step 3: Write minimal implementation**

Add local-first config resolution so runtime storage prefers a dedicated local DB path/default path instead of requiring `TURSO_DATABASE_URL`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest backend.tests.test_turso_store.TursoStoreTests.test_store_uses_local_db_path_env_by_default -v`
Expected: PASS

### Task 2: Add failing sync service tests

**Files:**
- Create: `backend/services/sync_service.py`
- Create: `backend/tests/test_sync_service.py`

- [ ] **Step 1: Write the failing test**

```python
def test_push_to_remote_copies_product_tables_from_local_to_remote():
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest backend.tests.test_sync_service -v`
Expected: FAIL because the sync service does not exist yet.

- [ ] **Step 3: Write minimal implementation**

Implement a sync service that opens local and remote stores and upserts users, projects, records, translations, junk strings, and include overrides to remote.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest backend.tests.test_sync_service -v`
Expected: PASS

### Task 3: Expose sync through the API

**Files:**
- Create: `backend/routers/sync.py`
- Modify: `backend/main.py`
- Test: `backend/tests/test_api_integration.py`

- [ ] **Step 1: Write the failing test**

```python
def test_sync_push_endpoint_populates_remote_database():
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest backend.tests.test_api_integration.ApiIntegrationTests.test_sync_push_endpoint_populates_remote_database -v`
Expected: FAIL because the endpoint does not exist yet.

- [ ] **Step 3: Write minimal implementation**

Add a sync router with a POST endpoint that invokes the sync service and returns counts/status.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest backend.tests.test_api_integration.ApiIntegrationTests.test_sync_push_endpoint_populates_remote_database -v`
Expected: PASS

### Task 4: Add frontend sync control

**Files:**
- Modify: `frontend/components/ProjectWorkspace.tsx`
- Optionally modify: `frontend/types.ts`

- [ ] **Step 1: Add UI behavior behind the existing workspace shell**

Add a `Sync to remote` button and state for idle, syncing, success, and error.

- [ ] **Step 2: Wire the API request**

POST to the sync endpoint and capture result summary/error.

- [ ] **Step 3: Verify manually**

Run: frontend locally and confirm the button reflects API state transitions.

### Task 5: Verify the integrated flow

**Files:**
- Test: `backend/tests/test_turso_store.py`
- Test: `backend/tests/test_sync_service.py`
- Test: `backend/tests/test_api_integration.py`

- [ ] **Step 1: Run targeted backend tests**

Run: `python -m unittest backend.tests.test_turso_store backend.tests.test_sync_service backend.tests.test_api_integration -v`

- [ ] **Step 2: Fix any regressions**

Make minimal follow-up changes until tests are green.

- [ ] **Step 3: Run lint/build checks that are practical**

Run: `npm run lint` in `frontend` if dependencies are already installed and the workspace is ready.
