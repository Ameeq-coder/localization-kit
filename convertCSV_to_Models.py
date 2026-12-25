import csv
import io
import uuid
from typing import List
from pathlib import Path
from models import FontObj, LocalizedString, StringRecord, SOURCE_LANGUAGE

def find_localization_csv(path_like: str | None = None) -> Path:
    if path_like is None:
        base = Path.cwd()
    else:
        base = Path(path_like)

    if base.is_file():
        name_lc = base.name.lower()
        if name_lc.startswith("localization") and name_lc.endswith(".csv"):
            return base
        raise FileNotFoundError(f"File provided does not match 'localization*.csv': {base}")

    if not base.exists() or not base.is_dir():
        raise FileNotFoundError(f"Path not found or not a directory: {base}")

    candidates = []
    for p in base.glob("*.csv"):
        name_lc = p.name.lower()
        if name_lc.startswith("localization") and name_lc.endswith(".csv"):
            candidates.append(p)

    if not candidates:
        raise FileNotFoundError(f"No CSV found in {base} starting with 'localization'.")

    newest = max(candidates, key=lambda p: p.stat().st_mtime)
    return newest

def _expect_headers(header: List[str]) -> None:
    required = ["Text"]
    for r in required:
        if r not in header:
            raise ValueError(f"Missing required column '{r}'. Found: {header}")

def _records_from_reader(reader: csv.DictReader) -> List[StringRecord]:
    header = reader.fieldnames or []
    _expect_headers(header)

    records: List[StringRecord] = []
    for idx, row in enumerate(reader, start=1):
        raw_text = (row.get("Text") or "").strip()

        if not raw_text:
            continue

        source_loc = LocalizedString(
            language_code=SOURCE_LANGUAGE,
            content=raw_text,
            font_obj=FontObj(),
            fits=True,
            domanually=False,
        )

        record = StringRecord(
            key=uuid.uuid4().hex,
            row_index=idx,
            source=source_loc,
            translations={},
        )
        records.append(record)

    return records

def convert_csv_to_string_records(csv_path: str | Path) -> List[StringRecord]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV not found: {csv_path}")

    with path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.DictReader(f)
        return _records_from_reader(reader)

def convert_csv_bytes_to_string_records(csv_content: bytes) -> List[StringRecord]:
    if not csv_content:
        return []

    decoded = csv_content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(decoded))
    return _records_from_reader(reader)
