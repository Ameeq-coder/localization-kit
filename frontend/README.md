# Frontend

This frontend is the operator UI for LocalizationKit.

It is a Next.js application that talks directly to the FastAPI backend and provides the workflows needed to manage localization projects end to end.

## Responsibilities

The frontend is responsible for:

- selecting one of the approved internal users
- listing projects for the selected user
- creating and deleting projects
- uploading CSV files or Xcode ZIP archives
- reviewing records and translations
- starting the translation pipeline
- polling background task progress
- merging partial translation updates into the live UI
- editing source text and manual translations
- marking strings as junk or restoring them
- exporting localization bundles
- triggering remote database sync

The frontend does not own translation logic or persistence rules. It is a client over the backend API.

## Entry Points

Main app entry:

- [app/page.tsx](frontend/app/page.tsx)

Main application shell:

- [components/LocalizationApp.tsx](frontend/components/LocalizationApp.tsx)

API base URL helper:

- [lib/api.ts](frontend/lib/api.ts)

## High-Level UI Flow

The app has three main states:

1. User selection
2. Project list
3. Project workspace

### User selection

The frontend starts by loading the approved users from `GET /api/users`.

### Project list

When a user is selected, the app loads projects from `GET /api/users/{username}/projects`.

From this screen the operator can:

- create a project
- delete a project
- enter a project workspace

### Project workspace

The workspace is the main operating surface for a project.

It loads:

- project metadata from `GET /api/projects/{project_id}`
- project records from `GET /api/projects/{project_id}/records`

It then exposes tabs and actions for:

- upload
- review
- junk
- single-string translation

## Important Components

- [components/LocalizationApp.tsx](frontend/components/LocalizationApp.tsx)
  Top-level view switching and project list state.

- [components/UserSelector.tsx](frontend/components/UserSelector.tsx)
  Approved-user selection screen.

- [components/ProjectsView.tsx](frontend/components/ProjectsView.tsx)
  Project grid and create/delete actions.

- [components/ProjectWorkspace.tsx](frontend/components/ProjectWorkspace.tsx)
  Main workspace shell, upload/review/junk/single-string flow, task polling, remote sync, and record-state batching.

- [components/UploadView.tsx](frontend/components/UploadView.tsx)
  Upload UI for CSV and Xcode ZIP imports.

- [components/ReviewView.tsx](frontend/components/ReviewView.tsx)
  Project review table, pipeline start, per-record editing, manual translation edits, and export action.

- [components/JunkView.tsx](frontend/components/JunkView.tsx)
  Review and restore junked records.

- [components/AdhocView.tsx](frontend/components/AdhocView.tsx)
  Single-string translation UI with merge-back-to-project support.

- [components/LlmUrlSettings.tsx](frontend/components/LlmUrlSettings.tsx)
  Dormant settings component retained for future use. It is not currently mounted in the live UI.

## Current Product Behavior

The current active mode shown in the UI is a single Google-based translation flow.

That means:

- there is no visible mode selector anymore
- `Google + LLM` is not part of the live UI contract
- the workspace shows a single read-only translation mode summary
- `ReviewView` shows translation status as `none`, `fit`, or `not_fit`

## Frontend State Model

The app keeps project and view state client-side:

- `users`
- `projectsByUser`
- `projectLoadStatusByUser`
- `currentView`

Inside the workspace, the app also tracks:

- loaded records
- processing status
- partial task progress
- overflow counts
- remote sync status
- pending junk/include batch changes
- pending row deletes

The frontend expects the backend to be the source of truth. After pipeline runs or manual changes, it persists the results back to the backend so future reloads and re-imports stay consistent.

## API Usage

Main frontend API calls include:

- `GET /api/users`
- `GET /api/users/{username}/projects`
- `POST /api/users/{username}/projects`
- `DELETE /api/projects/{project_id}`
- `GET /api/projects/{project_id}`
- `GET /api/projects/{project_id}/records`
- `POST /api/projects/{project_id}/upload-csv`
- `POST /api/projects/{project_id}/upload-xcode`
- `POST /api/process/start`
- `GET /api/process/{task_id}/status`
- `POST /api/process/save-results`
- `POST /api/process/adhoc`
- `POST /api/process/reprocess-record`
- `POST /api/process/manual-update`
- `POST /api/process/export-localization`
- `POST /api/process/update-csv-cell`
- `POST /api/process/append-csv-row`
- `POST /api/process/bulk-delete-csv-rows`
- `POST /api/projects/{project_id}/records/mark-junk-batch`
- `POST /api/projects/{project_id}/records/include-batch`
- `POST /api/sync/push-remote`

## Development

Install dependencies:

```bash
cd frontend
npm install
```

Run the dev server:

```bash
npm run dev
```

Other useful commands:

```bash
npm run lint
npm run build
```

Default local URL:

- `http://localhost:3000`

## Configuration

The frontend uses:

- `NEXT_PUBLIC_API_URL`

If unset, it falls back to:

- `http://localhost:8000/api`

## Notes For Future Changes

- Keep the frontend contract aligned with the backend routes in active use.
- Avoid reintroducing dead route usage without checking backend support.
- The workspace assumes backend persistence is authoritative, especially after upload, pipeline save, and manual review actions.
