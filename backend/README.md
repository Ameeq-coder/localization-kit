# Backend

This backend is the API and persistence layer for LocalizationKit.

It exposes project, import, processing, export, and sync endpoints and stores all working state in the local database by default.

## Responsibilities

The backend is responsible for:

- maintaining the approved internal user list
- creating, listing, and deleting projects
- importing CSV uploads
- importing zipped Xcode projects with Swift strings and localization files
- storing project records and translations
- running the translation pipeline in background threads
- saving reviewed or edited results back into the database
- exporting `Localization/<lang>.lproj/Localizable.strings`
- syncing the local database to a remote database when configured

## Entry Point

The application starts in [main.py](backend/main.py).

Key startup behavior:

- builds the FastAPI app
- enables permissive CORS for local development
- initializes the approved local users on startup
- mounts the routers under `/api`

## Main Modules

### Routers

- [routers/users.py](backend/routers/users.py)
  Returns the approved user list.

- [routers/projects.py](backend/routers/projects.py)
  Handles project CRUD, uploads, record listing, and junk/include batch actions.

- [routers/process.py](backend/routers/process.py)
  Handles async translation tasks, saving processed results, manual reprocess, ad-hoc translation, export, row edits, and manual translation updates.

- [routers/sync.py](backend/routers/sync.py)
  Pushes the local database snapshot to a configured remote database.

### Services

- [services/project_service.py](backend/services/project_service.py)
  Main orchestration layer for projects, records, uploads, and import behavior.

- [services/xcode_import_service.py](backend/services/xcode_import_service.py)
  Xcode ZIP parsing, localization extraction, translation reuse, and shared cache updates.

- [services/user_service.py](backend/services/user_service.py)
  Approved local user initialization and reconciliation.

- [services/junk_service.py](backend/services/junk_service.py)
  Applies junk/include state to project records.

- [services/sync_service.py](backend/services/sync_service.py)
  Copies the local product data set to a configured remote database.

### Storage

- [storage/turso_store.py](backend/storage/turso_store.py)
  Central database adapter used across the backend.

Although the class name references Turso, the current runtime is local-first:

- default DB path: `backend/local.db`
- driver: `libsql_experimental`
- optional remote sync path: configured separately through environment variables

## Database Schema

The canonical schema lives in [schema.sql](backend/schema.sql).

Important tables:

- `users`
- `projects`
- `project_records`
- `project_record_translations`
- `junk_strings`
- `project_included_strings`
- `google_translations`
- `llm_shortening_cache`

Important storage rules:

- deleting a project cascades through records and translations
- deleting a user cascades through projects
- user initialization must update users without destructive replace semantics
- `fits` is stored both on project translations and in the shared Google translation cache

## API Overview

### User endpoints

- `GET /api/users`

### Project endpoints

- `GET /api/users/{username}/projects`
- `POST /api/users/{username}/projects`
- `GET /api/projects/{project_id}`
- `DELETE /api/projects/{project_id}`
- `PUT /api/projects/{project_id}/llm-url`

### Upload and record endpoints

- `POST /api/projects/{project_id}/upload-csv`
- `POST /api/projects/{project_id}/upload-xcode`
- `GET /api/projects/{project_id}/records`
- `POST /api/projects/{project_id}/records/mark-junk-batch`
- `POST /api/projects/{project_id}/records/include-batch`

### Processing endpoints

- `POST /api/process/start`
- `GET /api/process/{task_id}/status`
- `POST /api/process/save-results`
- `POST /api/process/adhoc`
- `POST /api/process/reprocess-record`
- `POST /api/process/export-localization`
- `POST /api/process/update-csv-cell`
- `POST /api/process/append-csv-row`
- `POST /api/process/bulk-delete-csv-rows`
- `POST /api/process/manual-update`

### Sync endpoint

- `POST /api/sync/push-remote`

## Xcode Import Behavior

The Xcode import path is one of the most important backend features.

Expected ZIP contents:

- Swift source files containing user-facing strings
- `Localization/en.lproj/Localizable.strings`
- optional additional `Localization/<lang>.lproj/Localizable.strings`

Current behavior:

- supports wrapped archive roots and deeper nested `Localization/` folders
- merges Swift-derived strings with English localization keys
- supports multiple `Localizable.strings` files per language and merges them
- preserves translations from existing project rows on re-import
- reuses shared cache entries when available
- prefers the shortest trusted translation among imported files, project rows, and cache
- stores imported localization values as trusted `fit_state=fit`

## Fit Rules

Fit handling is intentionally stateful.

- newly translated Google strings are stored as `fit_state=none`
- reused values that already have `fit_state=fit` in DB/cache stay trusted
- imported localization-file strings are persisted as trusted `fit_state=fit`
- reviewers can explicitly mark translations as `fit` or `not_fit` in `ReviewView`

## Background Processing

The main project pipeline runs in-process on background threads and reports progress through an in-memory task registry in [routers/process.py](backend/routers/process.py).

That design is acceptable for local/internal usage, but it is not designed as a distributed job system. If this tool ever needs horizontal scaling, task storage and status tracking would need to move out of process memory.

## Environment

Main runtime variables:

- `LOCAL_DB_PATH`
  Overrides the default local database file.

- `TURSO_DATABASE_URL`
- `TURSO_AUTH_TOKEN`
  Used when a remote libSQL/Turso URL is required.

- `REMOTE_TURSO_DATABASE_URL`
- `REMOTE_TURSO_AUTH_TOKEN`
  Used by remote push sync.

## Running Locally

Install dependencies:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Start the API:

```bash
uvicorn backend.main:app --reload
```

The app is typically available at:

- `http://localhost:8000`

## Tests

Backend tests live in [tests](backend/tests).

Important categories:

- API integration
- storage behavior
- Xcode import parsing and regressions
- cache behavior
- sync behavior
- fit-measurement rules

There is also a manual Xcode import harness in [manual_tests/README.md](backend/manual_tests/README.md).
