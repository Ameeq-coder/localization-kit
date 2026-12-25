export interface User {
    username: string;
    display_name: string;
    created_at: string;
}

export interface Project {
    id: string;
    name: string;
    user_username: string;
    created_at: string;
    updated_at: string;
    csv_filename: string | null;
    record_count: number;
    translation_mode: 'google_only';
    llm_url: string | null;
}

export type TranslationFitState = 'none' | 'fit' | 'not_fit';

export interface Translation {
    language_name: string;
    text: string;
    fit_state: TranslationFitState;
}

export interface StringRecord {
    key: string;
    row_index?: number;
    source: {
        content: string;
    };
    translations: Record<string, Translation>;
    is_junk: boolean;
    is_included_override: boolean;
}

export interface ProjectUploadResult {
    filename: string;
    record_count: number;
    records: StringRecord[];
}

export interface AdhocTranslationResult {
    language_name: string;
    original: string;
    shortened: string;
    fit_state: TranslationFitState;
}

export interface AdhocResult {
    english: string;
    translations: Record<string, AdhocTranslationResult>;
}
