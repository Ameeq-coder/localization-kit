# Xcode Upload Backend Manual Test Design

## Goal

Validate the backend flow that uploads a zipped Xcode project, extracts localization data, persists the resulting records into SQLite/libsql tables, and returns the correct data through the fetch endpoint.

## Scope

Backend only.

In scope:

- `POST /api/projects/{project_id}/upload-xcode`
- `GET /api/projects/{project_id}/records`
- Direct DB verification of:
  - `projects`
  - `project_records`
  - `project_record_translations`
  - `junk_strings`
  - `project_included_strings`
- Re-import behavior and translation precedence
- Code review of the upload/merge/persist/fetch path

Out of scope:

- Frontend upload UI
- Remote sync
- Pipeline translation execution

## Approach

Use a manual harness in a new `backend/manual_tests/` area instead of extending the automated `backend/tests/` suite.

The harness will:

1. Create a temp SQLite database.
2. Boot the existing FastAPI app against that database.
3. Build small zipped Xcode-like fixtures with `Localization/*.lproj/Localizable.strings` and `.swift` files.
4. Create a project through the API.
5. Upload fixture zips through the real upload endpoint.
6. Fetch records through the real fetch endpoint.
7. Inspect the SQLite tables directly to confirm exact persistence.

## Test Categories

### Must-Pass Flow Cases

- Wrapped-root upload with Swift-only and localization-only strings
- Missing `en.lproj` fallback to Swift-only records
- Duplicate localization entries choosing the shorter translation
- Re-import without localizations preserving DB translations
- Re-import with localizations replacing previous translations
- Re-import removing stale records and stale translation rows
- Localization-only keys imported even if absent from Swift
- Unknown/non-default language codes round-tripping through DB and fetch
- Junk/include state still decorating fetched rows after re-import

### Diagnostic Risk Cases

- Deeper-than-expected `Localization` path nesting
- Multiple `Localizable.strings` files for the same language in one archive

These cases are expected to reveal current limitations or likely defects, not necessarily to pass.

## Outputs

- A manual runner script with readable per-case output
- Fixture helpers to keep each case explicit and isolated
- A short run guide
- A code review summary with concrete defect locations
