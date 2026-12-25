# Local-First Storage With Manual Remote Push Design

## Summary

The app should use a local database by default for all normal reads and writes. Remote Turso access becomes optional and is used only when the user manually triggers a push sync from the frontend.

This keeps the in-house product fast during normal use while preserving a way to populate or back up a remote database when needed.

## Goals

- Make local storage the default runtime mode.
- Remove remote latency from normal app usage.
- Add a manual frontend action to push local product data to a configured remote database.
- Keep the initial implementation simple by making sync push-only.

## Non-Goals

- Remote-to-local sync.
- Background or automatic sync.
- Live dual writes to local and remote on every request.
- Syncing performance/cache tables that are not source-of-truth product data.

## Current State

- `backend/storage/turso_store.py` already supports a local SQLite/libsql file path when `TURSO_DATABASE_URL` is a filesystem path.
- The app still assumes a single active store for normal runtime access.
- The frontend has no sync control.
- The backend has no service or endpoint that opens both a local and remote database and copies data between them.

## Proposed Architecture

### Runtime Storage

- Normal app runtime uses a local database file by default.
- The local database path is controlled by a dedicated env var and falls back to a repo-local default path.
- Existing project/user/process services continue to use a single store abstraction for local runtime work.

### Remote Sync

- Remote sync is optional and configured by separate env vars.
- A new sync service opens both the local store and the remote store.
- The service reads source-of-truth tables from local and upserts them into remote in foreign-key-safe order.
- Sync is initiated manually through a new API endpoint and frontend control.

## Configuration

### Local Runtime Database

- `LOCAL_DB_PATH` or similar dedicated env var for the local database file.
- Fallback default: `backend/local.db`.

### Remote Sync Database

- `REMOTE_TURSO_DATABASE_URL`
- `REMOTE_TURSO_AUTH_TOKEN`

If remote sync env vars are missing, the sync endpoint should return a clear error and the frontend should present the sync action as unavailable or failed with a useful message.

## Sync Scope

Sync these tables:

- `users`
- `projects`
- `project_records`
- `project_record_translations`
- `junk_strings`
- `project_included_strings`

Do not sync these tables initially:

- `google_translations`
- `llm_shortening_cache`

Reason: they are caches, not product source-of-truth, and syncing them increases payload and coupling without changing user-visible correctness.

## Data Flow

1. User clicks `Sync to remote` in the frontend.
2. Frontend sends a POST request to a new backend sync endpoint.
3. Backend validates remote sync configuration.
4. Backend opens both local and remote stores.
5. Backend copies local rows into remote using ordered upserts.
6. Backend returns counts per table and total elapsed time.
7. Frontend shows success/failure state and summary.

## Conflict Model

Initial implementation is push-only local-to-remote. Remote rows are treated as a destination copy, not an authority. If remote diverges later, local still wins during sync until a richer conflict model is designed.

## Error Handling

- Missing remote config: fail fast with a 400/500-class API response and clear message.
- Remote connection/auth failure: surface error to UI.
- Partial sync failure: fail the request, report progress counts when available, and avoid claiming success.
- Foreign key safety: write tables in dependency order.

## Backend Changes

- Add config helpers for local runtime DB path and remote sync DB credentials.
- Keep the existing store abstraction, but make normal runtime explicitly local-first.
- Add a dedicated sync service for local-to-remote push.
- Add a sync router/endpoint under `/api/sync`.

## Frontend Changes

- Add a manual `Sync to remote` control in the project workspace.
- Show idle, syncing, success, and failure states.
- Show result details from the backend response.

## Testing Strategy

- Add backend tests using two local sqlite files: one local, one acting as remote.
- Verify default runtime store uses local file config.
- Verify push sync populates an empty remote.
- Verify repeated sync updates changed rows without duplicating them.
- Verify source-of-truth tables sync while cache tables are ignored.
- Verify endpoint error behavior when remote config is missing.

## Risks

- The current store class is named `TursoStore`, which may become misleading once local-first is the default.
- Some root-level scripts also read `TURSO_DATABASE_URL`; they may need a follow-up pass if they should participate in the local-first defaults.
- Large remote syncs may eventually need progress reporting, but that is unnecessary for the first version.
