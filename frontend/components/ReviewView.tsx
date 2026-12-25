"use client"

import React, { useState } from 'react';
import { Play, Download, AlertCircle, Trash2, Edit, Save, ChevronDown, Ban, Layers, X, Copy, Check } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';
import { StringRecord, TranslationFitState } from '@/types';
import { API_URL } from '@/lib/api';
import TargetLanguageSelector from './TargetLanguageSelector';
import { ALL_TARGET_LANGUAGE_CODES } from '@/lib/languages';

interface ReviewViewProps {
    records: StringRecord[];
    onRemove: (record: StringRecord) => void;
    onStartProcessing: (languages: string[]) => void;
    isProcessing: boolean;

    onUpdateRecord: (updatedRecord: StringRecord, options?: { persist?: boolean }) => void;
    onMarkJunk: (record: StringRecord) => Promise<void>;
    projectId: string;
    progress: { completed: number; total: number } | null;
    overflowCounts: Record<string, number> | null;
}

export default function ReviewView({
    records,
    onRemove,
    onStartProcessing,
    isProcessing,

    onUpdateRecord,
    onMarkJunk,
    projectId,
    progress,
    overflowCounts
}: ReviewViewProps) {
    const [editingRecordKey, setEditingRecordKey] = useState<string | null>(null);
    const [editValues, setEditValues] = useState<{
        sourceText: string;
    }>({ sourceText: '' });
    const [isReprocessing, setIsReprocessing] = useState(false);
    const [translationEdits, setTranslationEdits] = useState<Record<string, string>>({});
    const [translationSaving, setTranslationSaving] = useState<Record<string, boolean>>({});
    const [translationEditing, setTranslationEditing] = useState<Record<string, boolean>>({});
    const [expandedRecords, setExpandedRecords] = useState<Record<string, boolean>>({});
    const [junkingKeys, setJunkingKeys] = useState<Record<string, boolean>>({});
    const [bulkEditRecord, setBulkEditRecord] = useState<StringRecord | null>(null);
    const [bulkEditText, setBulkEditText] = useState<string>('');
    const [bulkSaving, setBulkSaving] = useState(false);
    const [bulkCopied, setBulkCopied] = useState(false);
    const [selectedLanguages, setSelectedLanguages] = useState<string[]>([...ALL_TARGET_LANGUAGE_CODES]);

    const languageLabels: Record<string, string> = {
        ar: 'Arabic',
        ca: 'Catalan',
        cs: 'Czech',
        da: 'Danish',
        de: 'German',
        el: 'Greek',
        es: 'Spanish',
        fil: 'Filipino',
        fi: 'Finnish',
        fr: 'French',
        he: 'Hebrew',
        hi: 'Hindi',
        hr: 'Croatian',
        hu: 'Hungarian',
        id: 'Indonesian',
        it: 'Italian',
        ja: 'Japanese',
        ko: 'Korean',
        ms: 'Malay',
        nb: 'Norwegian Bokmal',
        ne: 'Nepali',
        nl: 'Dutch',
        pl: 'Polish',
        'pt-PT': 'Portuguese',
        ro: 'Romanian',
        ru: 'Russian',
        sk: 'Slovak',
        sv: 'Swedish',
        sw: 'Swahili',
        th: 'Thai',
        tr: 'Turkish',
        uk: 'Ukrainian',
        vi: 'Vietnamese',
        cy: 'Welsh',
        'zh-Hans': 'Chinese',
        'zh-HK': 'Hong Kong Chinese',
    };

    const getLanguageLabel = (langCode: string, languageName?: string) => {
        return languageLabels[langCode] || languageName || langCode;
    };

    const getNextFitState = (current: TranslationFitState): TranslationFitState => {
        if (current === 'fit') return 'not_fit';
        return 'fit';
    };

    const getFitStateClasses = (fitState: TranslationFitState) => {
        if (fitState === 'fit') {
            return {
                badge: "border-green-200 text-green-700 bg-green-50",
                panel: "bg-white border-slate-200 text-slate-900 group-hover:border-green-200",
            };
        }
        if (fitState === 'not_fit') {
            return {
                badge: "border-red-200 text-red-700 bg-red-50",
                panel: "bg-red-50/50 border-red-200 text-red-900",
            };
        }
        return {
            badge: "border-amber-200 text-amber-700 bg-amber-50",
            panel: "bg-amber-50/50 border-amber-200 text-amber-900",
        };
    };

    const handleToggleFitState = (record: StringRecord, lang: string) => {
        const currentTranslation = record.translations[lang];
        if (!currentTranslation) return;

        const nextState = getNextFitState(currentTranslation.fit_state);
        const updatedRecord: StringRecord = {
            ...record,
            translations: {
                ...record.translations,
                [lang]: {
                    ...currentTranslation,
                    fit_state: nextState,
                },
            },
        };
        onUpdateRecord(updatedRecord, { persist: true });
    };

    const handleMarkJunk = async (record: StringRecord) => {
        setJunkingKeys(prev => ({ ...prev, [record.key]: true }));
        try {
            await onMarkJunk(record);
        } finally {
            setJunkingKeys(prev => ({ ...prev, [record.key]: false }));
        }
    };

    const handleEditRecord = (record: StringRecord) => {
        setEditingRecordKey(record.key);
        setEditValues({
            sourceText: record.source.content,
        });
    };

    const handleCancelEdit = () => {
        setEditingRecordKey(null);
        setEditValues({ sourceText: '' });
    };

    const handleReprocess = async (record: StringRecord) => {
        setIsReprocessing(true);
        try {
            // 1. Update CSV if projectId exists and record has row_index
            if (projectId && record.row_index !== undefined && record.row_index >= 0) {
                const updates = [];
                if (editValues.sourceText !== record.source.content) {
                    updates.push({ column: 'source_text', value: editValues.sourceText });
                }

                // Execute updates sequentially
                for (const update of updates) {
                    await fetch(`${API_URL}/process/update-csv-cell`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            project_id: projectId,
                            row_index: record.row_index,
                            column: update.column,
                            value: update.value
                        })
                    });
                }
            }

            // 2. Reprocess record
            const res = await fetch(`${API_URL}/process/reprocess-record`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    key: record.key,
                    source_text: editValues.sourceText,
                    project_id: projectId
                })
            });

            const updatedRecord = await res.json();
            // Preserve row_index in the updated record
            updatedRecord.row_index = record.row_index;

            onUpdateRecord(updatedRecord, { persist: true });
            setEditingRecordKey(null);
        } catch (error) {
            console.error('Reprocess failed:', error);
            alert('Failed to reprocess record');
        } finally {
            setIsReprocessing(false);
        }
    };

    const handleTranslationChange = (key: string, value: string) => {
        setTranslationEdits(prev => ({ ...prev, [key]: value }));
    };

    const handleTranslationReset = (key: string, currentText: string) => {
        setTranslationEdits(prev => ({ ...prev, [key]: currentText }));
    };

    const handleSaveTranslation = async (record: StringRecord, lang: string, currentText: string) => {
        const tKey = `${record.key}:${lang}`;
        const newText = (translationEdits[tKey] ?? currentText).trim();
        if (!newText) {
            alert('Translation cannot be empty');
            return;
        }

        setTranslationSaving(prev => ({ ...prev, [tKey]: true }));
        try {
            const res = await fetch(`${API_URL}/process/manual-update`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    record_key: record.key,
                    lang,
                    new_translation: newText,
                    source_text: record.source.content,
                })
            });

            if (!res.ok) {
                throw new Error('Failed to update translation');
            }

            const result = await res.json();
            const updatedRecord: StringRecord = {
                ...record,
                translations: {
                    ...record.translations,
                    [lang]: {
                        ...record.translations[lang],
                        text: result.text,
                        fit_state: result.fit_state,
                    }
                }
            };

            onUpdateRecord(updatedRecord, { persist: true });
            setTranslationEdits(prev => ({ ...prev, [tKey]: result.text }));
            setTranslationEditing(prev => ({ ...prev, [tKey]: false }));
        } catch (error) {
            console.error('Failed to save translation:', error);
            alert('Failed to save translation');
        } finally {
            setTranslationSaving(prev => ({ ...prev, [tKey]: false }));
        }
    };

    const openBulkEdit = (record: StringRecord) => {
        const lines = Object.entries(record.translations || {}).map(([lang, loc]) => {
            const label = getLanguageLabel(lang, loc.language_name);
            return `${label}: ${loc.text}`;
        });
        setBulkEditText(lines.join('\n'));
        setBulkEditRecord(record);
    };

    const handleBulkCopy = async () => {
        try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                await navigator.clipboard.writeText(bulkEditText);
            } else {
                // Fallback for non-secure contexts (HTTP)
                const ta = document.createElement('textarea');
                ta.value = bulkEditText;
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.focus();
                ta.select();
                document.execCommand('copy');
                document.body.removeChild(ta);
            }
            setBulkCopied(true);
            setTimeout(() => setBulkCopied(false), 2000);
        } catch (err) {
            console.error('Copy failed:', err);
        }
    };

    const handleBulkSave = async () => {
        if (!bulkEditRecord) return;
        setBulkSaving(true);
        try {
            // Build a map of label -> lang code
            const labelToLang: Record<string, string> = {};
            Object.entries(bulkEditRecord.translations || {}).forEach(([lang, loc]) => {
                const label = getLanguageLabel(lang, loc.language_name);
                labelToLang[label] = lang;
            });

            // Parse the textarea: "Label: text"
            const parsed: Record<string, string> = {};
            for (const line of bulkEditText.split('\n')) {
                const colonIdx = line.indexOf(':');
                if (colonIdx === -1) continue;
                const label = line.slice(0, colonIdx).trim();
                const text = line.slice(colonIdx + 1).trim();
                if (label && text && labelToLang[label]) {
                    parsed[labelToLang[label]] = text;
                }
            }

            // Save only changed translations
            let updatedRecord = { ...bulkEditRecord, translations: { ...bulkEditRecord.translations } };
            for (const [lang, newText] of Object.entries(parsed)) {
                const currentText = bulkEditRecord.translations[lang]?.text;
                if (newText === currentText) continue;

                const res = await fetch(`${API_URL}/process/manual-update`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        record_key: bulkEditRecord.key,
                        lang,
                        new_translation: newText,
                        source_text: bulkEditRecord.source.content,
                    })
                });

                if (res.ok) {
                    const result = await res.json();
                    updatedRecord = {
                        ...updatedRecord,
                        translations: {
                            ...updatedRecord.translations,
                            [lang]: {
                                ...updatedRecord.translations[lang],
                                text: result.text,
                                fit_state: result.fit_state,
                            }
                        }
                    };
                }
            }

            onUpdateRecord(updatedRecord, { persist: true });
            setBulkEditRecord(null);
        } catch (err) {
            console.error('Bulk save failed:', err);
            alert('Failed to save some translations');
        } finally {
            setBulkSaving(false);
        }
    };

    const handleExportLocalization = async () => {
        try {
            const res = await fetch(`${API_URL}/process/export-localization`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(records)
            });

            if (!res.ok) {
                throw new Error('Export failed');
            }

            const blob = await res.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'Localization.zip';
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(url);
            document.body.removeChild(a);
        } catch (error) {
            console.error('Export localization failed:', error);
            alert('Failed to export localization');
        }
    };

    return (
        <div className="space-y-6">
            <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-start">
                <div className="flex gap-2 flex-wrap">
                    <Badge variant="secondary" className="text-sm">
                        {records.length} Records
                    </Badge>
                    <Badge variant="outline" className="text-sm">
                        {records.filter(r => r.translations && Object.keys(r.translations).length > 0).length} Processed
                    </Badge>
                    <Badge variant="outline" className="text-sm">
                        Google
                    </Badge>
                    {progress && progress.total > 0 && (
                        <Badge variant="outline" className="text-sm">
                            Processed {progress.completed}/{progress.total} ({Math.round((progress.completed / progress.total) * 100)}%)
                        </Badge>
                    )}
                    {overflowCounts && (
                        <Badge variant="outline" className="text-sm">
                            Completed {records.filter(record => {
                                const total = overflowCounts[record.key] ?? 0;
                                if (total === 0) return true;
                                const pending = Object.values(record.translations || {}).filter(
                                    t => t.fit_state === 'none'
                                ).length;
                                return pending === 0;
                            }).length}/{records.length}
                        </Badge>
                    )}
                </div>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                    <TargetLanguageSelector
                        selectedLanguages={selectedLanguages}
                        onChange={setSelectedLanguages}
                        disabled={isProcessing}
                        className="w-full sm:w-64"
                    />
                    <Button
                        onClick={() => onStartProcessing(selectedLanguages)}
                        disabled={isProcessing || records.length === 0 || selectedLanguages.length === 0}
                    >
                        <Play className="mr-2 h-4 w-4" />
                        {isProcessing ? 'Processing...' : 'Start Pipeline'}
                    </Button>
                    <Button variant="outline" onClick={handleExportLocalization} disabled={records.length === 0}>
                        <Download className="mr-2 h-4 w-4" />
                        Export Localization
                    </Button>
                </div>
            </div>

            {/* Records Table */}
            <div className="grid gap-4">
                {records.map((record) => (
                    (() => {
                        const isExpanded = expandedRecords[record.key] ?? false;
                        const translations = record.translations ? Object.entries(record.translations) : [];
                        const totalTranslations = translations.length;
                        const fitCount = translations.filter(([, loc]) => loc.fit_state === 'fit').length;
                        const notFitCount = translations.filter(([, loc]) => loc.fit_state === 'not_fit').length;
                        const pendingCount = translations.filter(([, loc]) => loc.fit_state === 'none').length;
                        const isJunking = junkingKeys[record.key] || false;

                        return (
                            <Card key={record.key} className="overflow-hidden border-slate-200 shadow-sm hover:shadow-md transition-shadow duration-200">
                                <div className="bg-white p-4 border-b border-slate-100 flex justify-between items-start gap-4">
                                    <div className="flex-1">
                                        <div className="text-lg font-semibold text-slate-900 leading-tight mb-2">
                                            {record.source.content}
                                        </div>
                                        {editingRecordKey === record.key ? (
                                            <div className="space-y-3 mt-2">
                                                <div>
                                                    <label className="text-xs text-slate-500">Source Text</label>
                                                    <Input
                                                        value={editValues.sourceText}
                                                        onChange={(e) => setEditValues(prev => ({ ...prev, sourceText: e.target.value }))}
                                                        className="h-9 text-sm"
                                                    />
                                                </div>
                                            </div>
                                        ) : (
                                            <div className="flex items-center gap-2">
                                                {record.row_index !== undefined && record.row_index >= 0 && (
                                                    <Badge variant="secondary" className="font-normal text-xs bg-slate-100 text-slate-600 hover:bg-slate-200">
                                                        Row {record.row_index}
                                                    </Badge>
                                                )}
                                                {totalTranslations > 0 && (
                                                    <Badge variant="outline" className="font-normal text-xs text-slate-500 border-slate-200">
                                                        {totalTranslations} translations
                                                    </Badge>
                                                )}
                                                {fitCount > 0 && (
                                                    <Badge variant="outline" className="font-normal text-xs text-green-700 border-green-200 bg-green-50">
                                                        {fitCount} fit
                                                    </Badge>
                                                )}
                                                {notFitCount > 0 && (
                                                    <Badge variant="outline" className="font-normal text-xs text-red-700 border-red-200 bg-red-50">
                                                        {notFitCount} not fit
                                                    </Badge>
                                                )}
                                                {pendingCount > 0 && (
                                                    <Badge variant="outline" className="font-normal text-xs text-red-600 border-red-200 bg-red-50">
                                                        {pendingCount} unreviewed
                                                    </Badge>
                                                )}
                                            </div>
                                        )}
                                    </div>
                                    <div className="flex gap-1">
                                        {totalTranslations > 0 && (
                                            <>
                                                <Button
                                                    variant="ghost"
                                                    size="icon"
                                                    className="h-8 w-8 text-slate-400 hover:text-violet-600 hover:bg-violet-50"
                                                    onClick={() => openBulkEdit(record)}
                                                    aria-label="Edit all translations at once"
                                                    title="Edit all translations"
                                                >
                                                    <Layers className="h-4 w-4" />
                                                </Button>
                                                <Button
                                                    variant="ghost"
                                                    size="icon"
                                                    className="h-8 w-8 text-slate-400 hover:text-slate-700 hover:bg-slate-100"
                                                    onClick={() => setExpandedRecords(prev => ({ ...prev, [record.key]: !isExpanded }))}
                                                    aria-label={isExpanded ? "Collapse translations" : "Expand translations"}
                                                >
                                                    <ChevronDown className={cn("h-4 w-4 transition-transform", !isExpanded && "-rotate-90")} />
                                                </Button>
                                            </>
                                        )}
                        {(() => {
                            if (!overflowCounts) return null;
                            const total = overflowCounts[record.key] ?? 0;
                            const pending = Object.values(record.translations || {}).filter(
                                t => t.fit_state === 'none'
                            ).length;
                            if (total === 0) {
                                return (
                                    <Badge variant="outline" className="font-normal text-xs text-green-700 border-green-200 bg-green-50">
                                        Complete
                                    </Badge>
                                );
                            }
                            const completed = Math.max(0, total - pending);
                            return (
                                <Badge variant="outline" className="font-normal text-xs text-slate-600 border-slate-200">
                                    Reviewed {completed}/{total}
                                </Badge>
                            );
                        })()}
                                        {editingRecordKey === record.key ? (
                                            <>
                                                <Button
                                                    variant="default"
                                                    size="sm"
                                                    className="h-8"
                                                    onClick={() => handleReprocess(record)}
                                                    disabled={isReprocessing}
                                                >
                                                    <Save className="h-3 w-3 mr-1" />
                                                    {isReprocessing ? 'Processing...' : 'Reprocess'}
                                                </Button>
                                                <Button
                                                    variant="outline"
                                                    size="sm"
                                                    className="h-8"
                                                    onClick={handleCancelEdit}
                                                    disabled={isReprocessing}
                                                >
                                                    Cancel
                                                </Button>
                                            </>
                                        ) : (
                                            <Button
                                                variant="ghost"
                                                size="icon"
                                                className="h-8 w-8 text-slate-400 hover:text-blue-600 hover:bg-blue-50"
                                                onClick={() => handleEditRecord(record)}
                                            >
                                                <Edit className="h-4 w-4" />
                                            </Button>
                                        )}
                                        <Button
                                            variant="ghost"
                                            size="sm"
                                            className="h-8 text-slate-500 hover:bg-amber-50 hover:text-amber-700"
                                            onClick={() => void handleMarkJunk(record)}
                                            disabled={isJunking || editingRecordKey === record.key}
                                        >
                                            <Ban className="mr-1 h-4 w-4" />
                                            {isJunking ? 'Junking...' : 'Mark Junk'}
                                        </Button>
                                        <Button
                                            variant="ghost"
                                            size="icon"
                                            className="h-8 w-8 text-slate-400 hover:text-red-600 hover:bg-red-50"
                                            onClick={() => onRemove(record)}
                                        >
                                            <Trash2 className="h-4 w-4" />
                                        </Button>
                                    </div>
                                </div>

                                {isExpanded && (record.translations && Object.keys(record.translations).length > 0) && (
                                    <div className="p-4 bg-slate-50/50 grid gap-3">
                                        {Object.entries(record.translations).map(([lang, loc]) => (
                                            <div key={lang} className="flex gap-3 items-start group">
                                                <div className="w-28 pt-2 flex justify-end">
                                                    {(() => {
                                                        const status = getFitStateClasses(loc.fit_state);
                                                        return (
                                                    <Badge variant="outline" className={cn(
                                                        "text-[11px] font-medium",
                                                        status.badge
                                                    )}>
                                                        {getLanguageLabel(lang, loc.language_name)}
                                                    </Badge>
                                                        );
                                                    })()}
                                                </div>
                                                <div className={cn("flex-1 p-3 rounded-lg text-sm border transition-colors", getFitStateClasses(loc.fit_state).panel)}>
                                                    {(() => {
                                                        const tKey = `${record.key}:${lang}`;
                                                        const value = translationEdits[tKey] ?? loc.text;
                                                        const isEditing = translationEditing[tKey] || false;
                                                        const isDirty = value !== loc.text;
                                                        const isSaving = translationSaving[tKey] || false;

                                                        if (!isEditing) {
                                                            return (
                                                                <div className="flex items-start justify-between gap-3">
                                                                    <div className="flex-1 text-sm leading-snug">{loc.text}</div>
                                                                    <div className="flex items-center gap-2">
                                                                        <Button
                                                                            variant="outline"
                                                                            size="sm"
                                                                            className="h-7"
                                                                            onClick={() => handleToggleFitState(record, lang)}
                                                                        >
                                                                            {loc.fit_state === 'fit' ? 'Mark Not Fit' : 'Mark Fit'}
                                                                        </Button>
                                                                        <Button
                                                                            variant="outline"
                                                                            size="sm"
                                                                            className="h-7"
                                                                            onClick={() => {
                                                                                setTranslationEditing(prev => ({ ...prev, [tKey]: true }));
                                                                                setTranslationEdits(prev => ({ ...prev, [tKey]: loc.text }));
                                                                            }}
                                                                        >
                                                                            Edit
                                                                        </Button>
                                                                    </div>
                                                                </div>
                                                            );
                                                        }

                                                        return (
                                                            <div className="space-y-2">
                                                                <textarea
                                                                    value={value}
                                                                    onChange={(e) => handleTranslationChange(tKey, e.target.value)}
                                                                    rows={2}
                                                                    className={cn(
                                                                        "w-full resize-y rounded-md border border-slate-200 bg-white px-2 py-1 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                                                                    )}
                                                                />
                                                                <div className="flex items-center justify-between">
                                                                    {loc.fit_state === 'none' ? (
                                                                        <div className="flex items-center gap-1.5 text-xs font-medium text-amber-700">
                                                                            <AlertCircle className="h-3.5 w-3.5" />
                                                                            <span>Unreviewed Google translation</span>
                                                                        </div>
                                                                    ) : loc.fit_state === 'not_fit' ? (
                                                                        <div className="flex items-center gap-1.5 text-xs font-medium text-red-600">
                                                                            <AlertCircle className="h-3.5 w-3.5" />
                                                                            <span>Marked Not Fit</span>
                                                                        </div>
                                                                    ) : (
                                                                        <span className="text-xs text-green-700 font-medium">Marked Fit</span>
                                                                    )}
                                                                    <div className="flex gap-2">
                                                                        <Button
                                                                            variant="outline"
                                                                            size="sm"
                                                                            className="h-7"
                                                                            onClick={() => {
                                                                                handleTranslationReset(tKey, loc.text);
                                                                                setTranslationEditing(prev => ({ ...prev, [tKey]: false }));
                                                                            }}
                                                                            disabled={isSaving}
                                                                        >
                                                                            Cancel
                                                                        </Button>
                                                                        <Button
                                                                            size="sm"
                                                                            className="h-7"
                                                                            onClick={() => handleSaveTranslation(record, lang, loc.text)}
                                                                            disabled={!isDirty || isSaving}
                                                                        >
                                                                            {isSaving ? 'Saving...' : 'Save'}
                                                                        </Button>
                                                                    </div>
                                                                </div>
                                                            </div>
                                                        );
                                                    })()}
                                                    {loc.fit_state === 'none' && !translationEditing[`${record.key}:${lang}`] && (
                                                        <div className="mt-2 flex items-center gap-1.5 text-xs text-amber-700 font-medium">
                                                            <AlertCircle className="h-3.5 w-3.5" />
                                                            <span>Unreviewed Google translation</span>
                                                        </div>
                                                    )}
                                                    {loc.fit_state === 'not_fit' && !translationEditing[`${record.key}:${lang}`] && (
                                                        <div className="mt-2 flex items-center gap-1.5 text-xs text-red-600 font-medium">
                                                            <AlertCircle className="h-3.5 w-3.5" />
                                                            <span>Marked Not Fit</span>
                                                        </div>
                                                    )}
                                                    {loc.fit_state === 'fit' && !translationEditing[`${record.key}:${lang}`] && (
                                                        <div className="mt-2 text-xs font-medium text-green-700">
                                                            Marked Fit
                                                        </div>
                                                    )}
                                                </div>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </Card>
                        );
                    })()
                ))}
            </div>

            {/* Bulk Edit Modal */}
            {bulkEditRecord && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm">
                    <div className="bg-white rounded-2xl shadow-2xl w-full max-w-2xl mx-4 flex flex-col" style={{ maxHeight: '85vh' }}>
                        {/* Header */}
                        <div className="flex items-start justify-between gap-4 px-6 pt-6 pb-4 border-b border-slate-100">
                            <div className="flex-1 min-w-0">
                                <p className="text-xs font-medium text-violet-600 uppercase tracking-wider mb-1">Bulk Edit All Translations</p>
                                <h2 className="text-base font-semibold text-slate-900 leading-snug truncate">{bulkEditRecord.source.content}</h2>
                                <p className="text-xs text-slate-400 mt-1">Each line: <span className="font-mono bg-slate-100 px-1 rounded">Language: translation</span>. Copy, edit externally, paste back, then save.</p>
                            </div>
                            <button
                                onClick={() => setBulkEditRecord(null)}
                                className="shrink-0 p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
                            >
                                <X className="h-4 w-4" />
                            </button>
                        </div>

                        {/* Textarea */}
                        <div className="flex-1 overflow-hidden px-6 py-4 flex flex-col gap-3">
                            <textarea
                                value={bulkEditText}
                                onChange={(e) => setBulkEditText(e.target.value)}
                                className="flex-1 w-full font-mono text-sm text-slate-800 bg-slate-50 border border-slate-200 rounded-xl p-4 resize-none focus:outline-none focus:ring-2 focus:ring-violet-400 focus:border-violet-300 transition-all"
                                style={{ minHeight: '320px', maxHeight: '480px' }}
                                spellCheck={false}
                            />
                        </div>

                        {/* Footer */}
                        <div className="flex items-center justify-between gap-3 px-6 pb-6 pt-2">
                            <button
                                onClick={handleBulkCopy}
                                className="flex items-center gap-2 text-sm text-slate-500 hover:text-violet-600 px-3 py-1.5 rounded-lg hover:bg-violet-50 transition-colors border border-slate-200 hover:border-violet-200"
                            >
                                {bulkCopied ? <Check className="h-4 w-4 text-green-600" /> : <Copy className="h-4 w-4" />}
                                {bulkCopied ? 'Copied!' : 'Copy all'}
                            </button>
                            <div className="flex gap-2">
                                <button
                                    onClick={() => setBulkEditRecord(null)}
                                    className="px-4 py-2 text-sm font-medium text-slate-600 rounded-lg border border-slate-200 hover:bg-slate-50 transition-colors"
                                    disabled={bulkSaving}
                                >
                                    Cancel
                                </button>
                                <button
                                    onClick={handleBulkSave}
                                    disabled={bulkSaving}
                                    className="px-5 py-2 text-sm font-semibold text-white rounded-lg bg-violet-600 hover:bg-violet-700 disabled:opacity-60 transition-colors flex items-center gap-2"
                                >
                                    {bulkSaving && (
                                        <span className="inline-block h-3.5 w-3.5 border-2 border-white/40 border-t-white rounded-full animate-spin" />
                                    )}
                                    {bulkSaving ? 'Saving...' : 'Save Changes'}
                                </button>
                            </div>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
