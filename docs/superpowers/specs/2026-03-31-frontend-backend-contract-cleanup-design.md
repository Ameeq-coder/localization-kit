# Frontend Backend Contract Cleanup Design

## Goal

Verify that the current frontend workspace flow uses the backend correctly, remove backend endpoints that no longer have a frontend consumer, and fix live frontend/backend contract bugs discovered during the audit.

## Current Live Frontend Contract

The active frontend uses these backend routes:

- `GET /api/users`
- `GET|POST /api/users/{username}/projects`
- `GET|DELETE /api/projects/{project_id}`
- `PUT /api/projects/{project_id}/translation-mode`
- `PUT /api/projects/{project_id}/llm-url`
- `POST /api/projects/{project_id}/upload-csv`
- `POST /api/projects/{project_id}/upload-xcode`
- `GET /api/projects/{project_id}/records`
- `POST /api/projects/{project_id}/records/mark-junk-batch`
- `POST /api/projects/{project_id}/records/include-batch`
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
- `POST /api/sync/push-remote`

## Dead Backend API Candidates

No current frontend references were found for:

- `GET /api/users/{username}`
- `PUT /api/projects/{project_id}`
- `PUT /api/projects/{project_id}/records`
- `POST /api/projects/{project_id}/records/{record_key}/mark-junk`
- `POST /api/projects/{project_id}/records/{record_key}/include`
- `POST /api/process/delete-csv-row`

## Live Contract Bug

The ad-hoc merge flow appends a row through `POST /api/process/append-csv-row`, but the frontend keeps a temporary local key instead of adopting the backend-returned key. That breaks later row actions that depend on the DB record key. The merged ad-hoc translations are also not persisted after the row is appended.

## Cleanup Scope

- Remove dead backend routes and route-only request models/helpers.
- Update tests to use the remaining supported bulk-delete flow.
- Fix the ad-hoc merge frontend flow so the UI adopts the backend key and persists the merged translations.
- Keep all currently used routes intact.
