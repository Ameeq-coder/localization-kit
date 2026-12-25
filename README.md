# LocalizationKit

LocalizationKit is an internal localization workflow tool for importing app strings, translating them, reviewing the results, and exporting localization bundles back out in a format that works well for Apple projects.

The repo is split into a FastAPI backend and a Next.js frontend:

- `backend/`: API, import pipeline, SQLite/libSQL storage, cache management, sync, and manual/backend tests
- `frontend/`: single-page operator UI for project creation, uploads, review, junk/include workflows, and export

## What The Tool Does

At a high level, the tool is built for this workflow:

1. Create a project for one of the approved internal users.
2. Upload either:
   - a CSV file of English strings, or
   - a zipped Xcode project containing Swift source plus `Localization/*.lproj/Localizable.strings`
3. Persist the extracted strings in the local database.
4. Reuse existing translations when possible from:
   - the current project
   - the shared translation cache
   - imported localization files from the uploaded Xcode project
5. Run Google-based translation for missing values.
6. Review strings, manually adjust translations, mark junk strings, or restore excluded ones.
7. Export the final localization set back to a zipped `Localization/` folder structure.
8. Optionally push the local database state to a configured remote database.

## Current Product Shape

The current active translation mode is `google_only`.

That means:

- Google translation is the active automated translation path.
- The old `Google + LLM` mode has been removed from the visible UI and from the active backend mode contract.
- Some dormant code paths and settings remain in the codebase for future experimentation, but they are not part of the live workflow.

## Architecture

### Backend

The backend is a FastAPI application rooted at [backend/main.py](backend/main.py).

It is responsible for:

- creating and listing projects
- importing CSV and Xcode ZIP payloads
- storing records and translations
- managing junk/include overrides
- running the translation pipeline
- saving reviewed results back into the database
- exporting `.lproj` bundles
- syncing local data to a remote database

Storage is handled through [backend/storage/turso_store.py](backend/storage/turso_store.py). Despite the name, the runtime is currently used in a local-first way with SQLite/libSQL access to `backend/local.db` unless environment variables override it.

### Frontend

The frontend is a Next.js app rooted at [frontend/app/page.tsx](frontend/app/page.tsx) and [frontend/components/LocalizationApp.tsx](frontend/components/LocalizationApp.tsx).

It is responsible for:

- user selection
- project list and creation
- upload flow
- review and edit flow
- junk/include flow
- ad-hoc single-string translation
- export and remote sync actions

The frontend talks directly to the backend over HTTP using `NEXT_PUBLIC_API_URL` or the default value in [frontend/lib/api.ts](frontend/lib/api.ts).

## Data Model

The main database schema lives in [backend/schema.sql](backend/schema.sql).

Core tables:

- `users`: approved internal operators
- `projects`: project metadata
- `project_records`: English/source rows per project
- `project_record_translations`: per-language translations and fit state
- `junk_strings`: global junk detection state
- `project_included_strings`: project-specific include overrides
- `google_translations`: shared translation cache
- `llm_shortening_cache`: dormant shortening cache table retained for later use

## Important Behavior

### Xcode import

Xcode import supports a zipped project that includes:

- Swift files for string extraction
- `Localization/<lang>.lproj/Localizable.strings`

Import behavior:

- merges Swift strings with English localization keys
- preserves existing project translations when re-importing
- keeps the shortest trusted translation among imported localization values and existing trusted project/cache values
- writes imported localization translations as trusted `fit_state=fit`
- keeps Google-generated translations as `fit_state=none` until they are reviewed

### Fit handling

The backend stores a tri-state `fit_state` on translations:

- `none` for unreviewed Google-generated translations
- `fit` for trusted localization imports and reviewed edits
- `not_fit` for manual reviewer rejection from `ReviewView`

### User initialization

Startup reconciles the approved local user list. This logic must preserve existing projects. The current implementation avoids destructive user replacement so project rows survive refreshes and restarts.

## Development

### Backend

Typical backend setup:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```

Default backend URL:

- `http://localhost:8000`

### Frontend

Typical frontend setup:

```bash
cd frontend
npm install
npm run dev
```

Default frontend URL:

- `http://localhost:3000`

## Tests

Backend coverage in this repo is centered around `unittest` suites under `backend/tests/`, plus manual Xcode import diagnostics under `backend/manual_tests/`.

Recent test focus areas include:

- Xcode import edge cases
- translation cache behavior
- project persistence
- sync behavior
- fit-handling rules for trusted reused translations

## Where To Read Next

- [backend/README.md](backend/README.md)
- [frontend/README.md](frontend/README.md)
