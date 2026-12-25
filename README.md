# LocalizationKit

LocalizationKit is an open-source localization workflow tool for Apple projects. Import app strings, translate them, review the results, and export `.lproj` bundles.

## Features

- Import English strings from a CSV file or a zipped Xcode project
- Extract strings from Swift source and `Localizable.strings`
- Reuse translations from the project, a shared cache, and imported files
- Translate missing values with Google Translate
- Review and edit translations, and mark junk strings
- Export a zipped `Localization/` folder
- Optionally sync the local database to a remote one

## How It Works

1. Create a project for one of the predefined local users.
2. Upload a CSV file or a zipped Xcode project.
3. Run translation for missing values.
4. Review and adjust the results.
5. Export the localization bundle.

## Architecture

| Part | Stack | Role |
|---|---|---|
| [backend/](backend/) | FastAPI, SQLite/libSQL | Import, translation, storage, export, sync |
| [frontend/](frontend/) | Next.js | Upload, review and export UI |

The active translation mode is `google_only`.

### Translation Review States

- `none`: unreviewed machine translation
- `fit`: trusted import or reviewed edit
- `not_fit`: rejected by a reviewer

## Getting Started

### Backend

Run from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload
```

Runs at `http://localhost:8000`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Runs at `http://localhost:3000`. Set `NEXT_PUBLIC_API_URL` to use a different backend URL.

## Roadmap

- Android `strings.xml` support (planned)
- Flutter `.arb` support (planned)

## More Documentation

- [Backend README](backend/README.md)
- [Frontend README](frontend/README.md)
- [Database schema](backend/schema.sql)

## License

MIT. See [LICENSE](LICENSE).
