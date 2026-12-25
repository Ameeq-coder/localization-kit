PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    user_username TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    csv_filename TEXT,
    record_count INTEGER NOT NULL DEFAULT 0,
    translation_mode TEXT NOT NULL DEFAULT 'google_only',
    llm_url TEXT,
    FOREIGN KEY (user_username) REFERENCES users(username) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    record_key TEXT NOT NULL,
    row_index INTEGER,
    source_language TEXT NOT NULL,
    source_content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_record_translations (
    project_record_id INTEGER NOT NULL,
    lang_code TEXT NOT NULL,
    translation_text TEXT NOT NULL,
    fit_state TEXT NOT NULL DEFAULT 'none',
    fits INTEGER NOT NULL DEFAULT 0,
    needs_manual_review INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_record_id, lang_code),
    FOREIGN KEY (project_record_id) REFERENCES project_records(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS junk_strings (
    source_content TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_included_strings (
    project_id TEXT NOT NULL,
    source_content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, source_content),
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS google_translations (
    english_text TEXT NOT NULL,
    lang_code TEXT NOT NULL,
    translation TEXT NOT NULL,
    fit_state TEXT NOT NULL DEFAULT 'none',
    fits INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (english_text, lang_code)
);

CREATE TABLE IF NOT EXISTS llm_shortening_cache (
    english_text TEXT NOT NULL,
    lang_code TEXT NOT NULL,
    shortened_translation TEXT NOT NULL,
    fits INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (english_text, lang_code)
);

CREATE INDEX IF NOT EXISTS idx_projects_user_username
ON projects(user_username);

CREATE INDEX IF NOT EXISTS idx_project_records_project_id
ON project_records(project_id);

CREATE INDEX IF NOT EXISTS idx_project_records_project_record_key
ON project_records(project_id, record_key);

CREATE INDEX IF NOT EXISTS idx_project_records_project_row_index
ON project_records(project_id, row_index);

CREATE INDEX IF NOT EXISTS idx_project_records_project_row_order
ON project_records(project_id, row_index, id);

CREATE INDEX IF NOT EXISTS idx_project_included_strings_project_id
ON project_included_strings(project_id);

CREATE INDEX IF NOT EXISTS idx_google_translations_text
ON google_translations(english_text);

CREATE INDEX IF NOT EXISTS idx_llm_shortening_cache_text
ON llm_shortening_cache(english_text);
