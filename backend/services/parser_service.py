"""Service to extract localizable strings from Xcode project archives."""

from __future__ import annotations

import logging
import os
import re
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from typing import List

from models import FontObj, LocalizedString, StringRecord, SOURCE_LANGUAGE

logger = logging.getLogger(__name__)

# Regex to detect lines that should be skipped entirely.
# Extended to cover logging, analytics, assertions, notification names, and
# cell/view reuse identifiers that produce non-UI string literals.
_SKIP_LINE_RE = re.compile(
    r'\b(?:'
    r'print|debugPrint|NSLog|os_log|'
    r'Logger\.(?:debug|info|warning|error|critical)|'
    r'log\.(?:debug|info|warning|error)|'
    r'assert(?:ionFailure)?|preconditionFailure|fatalError|'
    r'Analytics|Mixpanel|Crashlytics|Amplitude|'
    r'Notification\.Name|NSNotification\.Name|'
    r'dequeueReusableCell|dequeueReusableSupplementaryView|'
    r'withIdentifier|reuseIdentifier|'
    r'accessibilityIdentifier|accessibilityHint'
    r')\s*[.(:]'
)

# Regex to strip systemImage: "..." parameters from lines like Label().
# This removes the systemImage value so it isn't extracted, while keeping
# the user-facing label string intact.
_SYSTEM_IMAGE_PARAM_RE = re.compile(r'systemImage\s*:\s*"(?:[^"\\]|\\.)*"')

# Regex to strip string literals used in comparison context.
# e.g.  `if state == "quite"` or `"admin" != role`  →  the quoted value is not UI text.
_COMPARISON_STRING_RE = re.compile(
    r'(?:==|!=)\s*"(?:[^"\\]|\\.)*"|"(?:[^"\\]|\\.)*"\s*(?:==|!=)'
)

# Regex to strip string literals used as switch-case labels.
# e.g.  `case "light":` or `case "dark", "amoled":`  →  raw values, not UI text.
_SWITCH_CASE_STRING_RE = re.compile(r'\bcase\s+"(?:[^"\\]|\\.)*"')

# Regexes and hints used to infer interpolation placeholder types.
_NUMERIC_LITERAL_RE = re.compile(r'^[+-]?\d+(?:_\d+)*(?:\.\d+(?:_\d+)*)?$')
_IDENTIFIER_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
_CAMEL_CASE_PART_RE = re.compile(r'[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+')
_NUMERIC_CAST_PREFIXES: tuple[str, ...] = (
    "Int(",
    "Int8(",
    "Int16(",
    "Int32(",
    "Int64(",
    "UInt(",
    "UInt8(",
    "UInt16(",
    "UInt32(",
    "UInt64(",
    "Double(",
    "Float(",
    "CGFloat(",
    "Decimal(",
    "NSNumber(",
)
_NUMERIC_HINT_TOKENS: frozenset[str] = frozenset({
    "age",
    "amount",
    "balance",
    "count",
    "day",
    "days",
    "hour",
    "hours",
    "index",
    "level",
    "minute",
    "minutes",
    "month",
    "months",
    "number",
    "percent",
    "percentage",
    "position",
    "price",
    "progress",
    "quantity",
    "qty",
    "rank",
    "score",
    "second",
    "seconds",
    "size",
    "step",
    "steps",
    "time",
    "total",
    "value",
    "width",
    "height",
    "year",
    "years",
})

# Patterns to skip – common Swift boilerplate that shouldn't be localised
_SKIP_PATTERNS: set[str] = {
    "",           # empty strings
    " ",          # single space
    "\\n",        # escaped newline
    "\\t",        # escaped tab
}

# Short single-word strings that look like identifiers but ARE valid UI labels.
# Without this list they would be filtered by the lowercase-word heuristic below.
_KNOWN_UI_WORDS: frozenset[str] = frozenset({
    "ok", "yes", "no", "cancel", "done", "save", "edit", "next", "back",
    "skip", "close", "open", "add", "delete", "remove", "send", "share",
    "copy", "paste", "cut", "undo", "redo", "search", "clear", "reset",
    "loading", "error", "success", "warning", "info", "more", "less",
    "retry", "refresh", "update", "confirm", "allow", "deny", "enable",
    "disable", "logout", "login", "signup", "continue", "submit", "apply",
})

# Skip common dependency/build folders that are large and usually not user-localisable.
_EXCLUDED_PATH_PARTS: set[str] = {
    "__MACOSX",
    "Pods",
    "Carthage",
    "SourcePackages",
    "DerivedData",
    ".build",
    "build",
    "Build",
}


def _expression_tokens(expression: str) -> list[str]:
    tokens: list[str] = []
    for identifier in _IDENTIFIER_RE.findall(expression):
        parts = _CAMEL_CASE_PART_RE.findall(identifier)
        if parts:
            tokens.extend(part.lower() for part in parts)
        else:
            tokens.append(identifier.lower())
    return tokens


def _interpolation_placeholder(expression: str) -> str:
    candidate = expression.strip()
    if not candidate:
        return "%@"

    compact = re.sub(r"\s+", "", candidate)
    if _NUMERIC_LITERAL_RE.fullmatch(compact):
        return "%d"
    if compact.startswith(_NUMERIC_CAST_PREFIXES):
        return "%d"

    tokens = _expression_tokens(candidate)
    if any(token in _NUMERIC_HINT_TOKENS for token in tokens):
        return "%d"

    return "%@"


def _clean_interpolation(text: str) -> str:
    """Replace Swift interpolation placeholders with stable format tokens."""
    result: list[str] = []
    index = 0
    while index < len(text):
        if text[index] != "\\" or index + 1 >= len(text) or text[index + 1] != "(":
            result.append(text[index])
            index += 1
            continue

        depth = 1
        expr_start = index + 2
        cursor = expr_start
        while cursor < len(text) and depth > 0:
            char = text[cursor]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            cursor += 1

        if depth != 0:
            result.append(text[index])
            index += 1
            continue

        expression = text[expr_start:cursor - 1]
        result.append(_interpolation_placeholder(expression))
        index = cursor

    return "".join(result).strip()


def _extract_swift_string_literals(source_line: str) -> list[str]:
    """Extract double-quoted Swift string literals from one line."""
    literals: list[str] = []
    current: list[str] = []
    in_string = False
    interpolation_depth = 0
    index = 0

    while index < len(source_line):
        char = source_line[index]
        next_char = source_line[index + 1] if index + 1 < len(source_line) else ""

        if not in_string:
            if char == '"':
                in_string = True
                current = []
            index += 1
            continue

        if interpolation_depth == 0:
            if char == "\\" and next_char == "(":
                current.append("\\(")
                interpolation_depth = 1
                index += 2
                continue
            if char == "\\" and next_char in {'"', "\\"}:
                current.append(char)
                current.append(next_char)
                index += 2
                continue
            if char == '"':
                literals.append("".join(current))
                in_string = False
                current = []
                index += 1
                continue
            current.append(char)
            index += 1
            continue

        current.append(char)
        if char == "(":
            interpolation_depth += 1
        elif char == ")":
            interpolation_depth -= 1
        index += 1

    return literals


def _strip_function_calls(source_line: str, function_names: tuple[str, ...]) -> str:
    """Remove selected function calls while keeping the rest of the line intact."""
    result: list[str] = []
    index = 0
    line_length = len(source_line)

    while index < line_length:
        matched_name = None
        for function_name in function_names:
            if source_line.startswith(function_name, index):
                prev_char = source_line[index - 1] if index > 0 else ""
                if prev_char and (prev_char.isalnum() or prev_char == "_"):
                    continue
                after_name = index + len(function_name)
                while after_name < line_length and source_line[after_name].isspace():
                    after_name += 1
                if after_name < line_length and source_line[after_name] == "(":
                    matched_name = function_name
                    break

        if matched_name is None:
            result.append(source_line[index])
            index += 1
            continue

        cursor = index + len(matched_name)
        while cursor < line_length and source_line[cursor].isspace():
            cursor += 1

        depth = 1
        cursor += 1  # skip opening parenthesis
        in_string = False
        while cursor < line_length and depth > 0:
            char = source_line[cursor]
            next_char = source_line[cursor + 1] if cursor + 1 < line_length else ""

            if in_string:
                if char == "\\" and next_char:
                    cursor += 2
                    continue
                if char == '"':
                    in_string = False
                cursor += 1
                continue

            if char == '"':
                in_string = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            cursor += 1

        index = cursor

    return "".join(result)


def _is_localisable(text: str) -> bool:
    """Return True if the string looks like it should be localised."""
    stripped = text.strip()
    if stripped in _SKIP_PATTERNS:
        return False
    # Skip strings that are only whitespace / special chars
    if not any(c.isalpha() for c in stripped):
        return False
    # Skip very short identifiers (single char like "x", "y")
    if len(stripped) <= 1:
        return False
    # Skip URL-like strings (http/https or bare www.)
    if "://" in stripped or stripped.startswith("www."):
        return False
    # Skip reverse-domain identifiers with no spaces (e.g. "com.company.feature")
    if " " not in stripped and "." in stripped:
        import re as _re
        if _re.match(r'^[a-z]{2,}\.', stripped):
            return False
    # Skip strings that look like file or URL paths (slashes but no spaces)
    if "/" in stripped and " " not in stripped:
        return False
    # Skip single all-lowercase words that are clearly identifier/value strings
    # (e.g. "quite", "none", "left", "right", "true").  Explicit UI words are
    # kept via the allow-list so common button labels are not accidentally removed.
    if " " not in stripped and stripped == stripped.lower():
        if stripped not in _KNOWN_UI_WORDS:
            return False
    return True


def extract_strings_from_swift(source: str) -> List[str]:
    """Extract unique double-quoted string literals from Swift source code.

    Skips strings that appear in single-line comments (``// ...``),
    inside ``Image()`` / ``UIImage()`` blocks, and ``systemImage:``
    parameter values (e.g. in ``Label()``).

    Returns deduplicated strings in order of first appearance.
    Exact matching is used — spacing differences are considered unique.
    """
    seen: set[str] = set()
    strings: list[str] = []

    for line in source.splitlines():
        # Fast path: most lines have no localisable string literal.
        if '"' not in line:
            continue

        # Strip single-line comments before scanning
        code_part = line.split("//", 1)[0]

        # Skip lines containing logging, analytics, Image/UIImage, etc.
        if _SKIP_LINE_RE.search(code_part):
            continue

        # Remove systemImage: "..." params so they aren't extracted
        # (e.g. Label("Share App", systemImage: "square.and.arrow.up"))
        code_part = _SYSTEM_IMAGE_PARAM_RE.sub("", code_part)
        code_part = _strip_function_calls(code_part, ("Image", "UIImage"))

        # Strip strings used only as comparison values – they are not UI text.
        # e.g.  if role == "admin" { … }   →   if role ==  { … }
        code_part = _COMPARISON_STRING_RE.sub("", code_part)

        # Strip strings used as switch-case labels (raw enum values, not UI text).
        # e.g.  case "light":   →   case :
        code_part = _SWITCH_CASE_STRING_RE.sub("", code_part)

        for value in _extract_swift_string_literals(code_part):
            # Strip Swift interpolation like \(daysText)
            value = _clean_interpolation(value)
            if _is_localisable(value) and value not in seen:
                seen.add(value)
                strings.append(value)

    return strings


def _parse_swift_file(file_content: str) -> List[str]:
    """Worker function for process-based parsing."""
    return extract_strings_from_swift(file_content)


def _should_skip_zip_entry(entry_name: str) -> bool:
    if entry_name.endswith("/"):
        return True

    parts = [part for part in entry_name.split("/") if part]
    if not parts:
        return True

    if any(part.startswith(".") for part in parts):
        return True

    if any(part in _EXCLUDED_PATH_PARTS for part in parts):
        return True

    return False


def _extract_strings_from_swift_sources(
    swift_files: list[str],
    total_chars: int,
    overall_start: float,
) -> list[str]:
    if not swift_files:
        total_elapsed = time.perf_counter() - overall_start
        logger.info("[extract][zip] no_swift_files total_elapsed=%.3fs", total_elapsed)
        return []

    parse_start = time.perf_counter()
    seen: set[str] = set()
    ordered: list[str] = []

    # In local benchmarks, threading was slower for this parser (GIL + overhead).
    # Use process workers only for large payloads where spawn/pickling overhead is amortised.
    use_process_pool = (
        len(swift_files) >= 80
        and total_chars >= 5_000_000
        and (os.cpu_count() or 1) > 1
    )

    if not use_process_pool:
        logger.info("[extract][parse] mode=sequential")
        for content in swift_files:
            for s in extract_strings_from_swift(content):
                if s not in seen:
                    seen.add(s)
                    ordered.append(s)
        parse_elapsed = time.perf_counter() - parse_start
        total_elapsed = time.perf_counter() - overall_start
        logger.info(
            "[extract][parse] done unique_strings=%s parse_elapsed=%.3fs total_elapsed=%.3fs",
            len(ordered),
            parse_elapsed,
            total_elapsed,
        )
        return ordered

    max_workers = min(os.cpu_count() or 4, 8)
    logger.info("[extract][parse] mode=process_pool workers=%s", max_workers)
    try:
        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            chunksize = max(1, len(swift_files) // (max_workers * 4))
            logger.info("[extract][parse] chunksize=%s", chunksize)
            for file_strings in executor.map(_parse_swift_file, swift_files, chunksize=chunksize):
                for s in file_strings:
                    if s not in seen:
                        seen.add(s)
                        ordered.append(s)
    except Exception:
        logger.warning("[extract][parse] process_pool_failed fallback=sequential", exc_info=True)
        for content in swift_files:
            for s in extract_strings_from_swift(content):
                if s not in seen:
                    seen.add(s)
                    ordered.append(s)

    parse_elapsed = time.perf_counter() - parse_start
    total_elapsed = time.perf_counter() - overall_start
    logger.info(
        "[extract][parse] done unique_strings=%s parse_elapsed=%.3fs total_elapsed=%.3fs",
        len(ordered),
        parse_elapsed,
        total_elapsed,
    )
    return ordered


def extract_strings_from_zip(zip_content: bytes) -> List[str]:
    """Unzip *zip_content* and extract unique strings from all ``.swift`` files."""
    import io
    import zipfile

    overall_start = time.perf_counter()
    logger.info("[extract][zip] start bytes=%s", len(zip_content))

    read_start = time.perf_counter()
    swift_files: list[str] = []
    total_chars = 0
    scanned_entries = 0
    skipped_entries = 0
    decoded_errors = 0

    with zipfile.ZipFile(io.BytesIO(zip_content)) as zf:
        for info in zf.infolist():
            scanned_entries += 1
            entry = info.filename

            if _should_skip_zip_entry(entry):
                skipped_entries += 1
                continue

            if not entry.lower().endswith(".swift"):
                skipped_entries += 1
                continue

            try:
                raw = zf.read(entry)
                text = raw.decode("utf-8", errors="replace")
                swift_files.append(text)
                total_chars += len(text)
            except Exception:
                decoded_errors += 1
                continue

    read_elapsed = time.perf_counter() - read_start
    logger.info(
        "[extract][zip] read_complete files=%s total_chars=%s scanned=%s "
        "skipped=%s decode_errors=%s elapsed=%.3fs",
        len(swift_files),
        total_chars,
        scanned_entries,
        skipped_entries,
        decoded_errors,
        read_elapsed,
    )

    return _extract_strings_from_swift_sources(
        swift_files=swift_files,
        total_chars=total_chars,
        overall_start=overall_start,
    )


def strings_to_records(strings: List[str]) -> List[StringRecord]:
    """Convert a list of raw strings into ``StringRecord`` objects."""
    records: list[StringRecord] = []
    for idx, text in enumerate(strings, start=1):
        source = LocalizedString(
            language_code=SOURCE_LANGUAGE,
            content=text,
            font_obj=FontObj(),
            fits=True,
            domanually=False,
        )
        record = StringRecord(
            key=uuid.uuid4().hex,
            row_index=idx,
            source=source,
            translations={},
        )
        records.append(record)
    return records
