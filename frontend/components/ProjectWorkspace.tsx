"use client"

import React, { useState, useEffect, useRef, useCallback } from 'react';
import { User, Project, StringRecord, AdhocResult, ProjectUploadResult } from '@/types';
import { Button } from '@/components/ui/button';
import { ArrowLeft, Layers } from 'lucide-react';
import UploadView from './UploadView';
import ReviewView from './ReviewView';
import AdhocView from './AdhocView';
import JunkView from './JunkView';
import { API_URL } from '@/lib/api';
import { getActiveRecords, getJunkRecords } from '@/lib/record-state';

interface ProjectWorkspaceProps {
    user: User;
    project: Project;
    onProjectUpdate: (projectId: string, updates: Partial<Project>) => void;
    onBack: () => void;
}

type RecordStateAction = 'junk' | 'include';

type PendingRecordStateChange = {
    key: string;
    source_content: string;
    action: RecordStateAction;
    previousState: Pick<StringRecord, 'is_junk' | 'is_included_override'>;
};

const RECORD_STATE_BATCH_DELAY_MS = 400;
const RECORD_STATE_BATCH_SIZE = 25;

export default function ProjectWorkspace({
    user,
    project,
    onProjectUpdate,
    onBack,
}: ProjectWorkspaceProps) {
    const [activeTab, setActiveTab] = useState<'upload' | 'review' | 'junk' | 'single-string'>('upload');
    const [records, setRecords] = useState<StringRecord[]>([]);
    const [isProcessing, setIsProcessing] = useState(false);
    const [isSyncingRemote, setIsSyncingRemote] = useState(false);
    const [remoteSyncStatus, setRemoteSyncStatus] = useState<{
        tone: 'success' | 'error';
        message: string;
    } | null>(null);
    const [processingProgress, setProcessingProgress] = useState<{ completed: number; total: number } | null>(null);
    const [overflowCounts, setOverflowCounts] = useState<Record<string, number> | null>(null);
    const pollingTimeoutRef = useRef<number | null>(null);
    const syncedRecordCountRef = useRef(project.record_count);
    const visibleRecords = getActiveRecords(records);
    const junkedRecords = getJunkRecords(records);

    const selectDefaultTab = useCallback((nextRecords: StringRecord[]) => {
        if (getActiveRecords(nextRecords).length > 0) {
            setActiveTab('review');
            return;
        }
        if (getJunkRecords(nextRecords).length > 0) {
            setActiveTab('junk');
            return;
        }
        setActiveTab('upload');
    }, []);

    const mergeProcessedRecords = useCallback((current: StringRecord[], processed: StringRecord[]) => {
        if (processed.length === 0) {
            return current;
        }

        const processedByKey = new Map(processed.map(record => [record.key, record]));
        return current.map(record => {
            const updated = processedByKey.get(record.key);
            if (!updated) {
                return record;
            }
            return {
                ...record,
                ...updated,
                is_junk: record.is_junk,
                is_included_override: record.is_included_override,
            };
        });
    }, []);

    const fetchProjectMetadata = useCallback(async (): Promise<Project> => {
        const res = await fetch(`${API_URL}/projects/${project.id}`);
        if (!res.ok) {
            throw new Error('Failed to load project');
        }

        return res.json();
    }, [project.id]);

    const fetchProjectRecords = useCallback(async (): Promise<StringRecord[]> => {
        const res = await fetch(`${API_URL}/projects/${project.id}/records`);
        if (!res.ok) {
            throw new Error('Failed to load project records');
        }

        return res.json();
    }, [project.id]);

    useEffect(() => {
        let isMounted = true;

        const loadProjectData = async () => {
            try {
                const [metadata, initialRecords] = await Promise.all([
                    fetchProjectMetadata(),
                    fetchProjectRecords(),
                ]);
                if (!isMounted) {
                    return;
                }

                let nextRecords = initialRecords;
                if (nextRecords.length === 0 && metadata.record_count > 0) {
                    nextRecords = await fetchProjectRecords();
                    if (!isMounted) {
                        return;
                    }
                }

                setRecords(nextRecords);
                setIsProcessing(false);
                setProcessingProgress(null);
                setOverflowCounts(null);
                selectDefaultTab(nextRecords);
                onProjectUpdate(project.id, {
                    name: metadata.name,
                    csv_filename: metadata.csv_filename ?? null,
                    record_count: metadata.record_count ?? nextRecords.length,
                    translation_mode: 'google_only',
                    llm_url: metadata.llm_url ?? null,
                    updated_at: metadata.updated_at,
                });
            } catch (error) {
                console.error('Error loading project:', error);
                alert('Failed to load project');
            }
        };

        void loadProjectData();

        return () => {
            isMounted = false;
        };
    }, [fetchProjectMetadata, fetchProjectRecords, onProjectUpdate, project.id, selectDefaultTab]);

    useEffect(() => {
        if (activeTab === 'review' && visibleRecords.length === 0 && junkedRecords.length > 0) {
            setActiveTab('junk');
        }
        if (activeTab === 'junk' && junkedRecords.length === 0 && visibleRecords.length > 0) {
            setActiveTab('review');
        }
    }, [activeTab, junkedRecords.length, visibleRecords.length]);

    useEffect(() => {
        return () => {
            if (pollingTimeoutRef.current !== null) {
                window.clearTimeout(pollingTimeoutRef.current);
                pollingTimeoutRef.current = null;
            }
        };
    }, []);

    useEffect(() => {
        syncedRecordCountRef.current = project.record_count;
    }, [project.id, project.record_count]);

    useEffect(() => {
        if (records.length === syncedRecordCountRef.current) {
            return;
        }

        syncedRecordCountRef.current = records.length;
        onProjectUpdate(project.id, {
            record_count: records.length,
            updated_at: new Date().toISOString(),
        });
    }, [onProjectUpdate, project.id, records.length]);

    const handleSyncToRemote = async () => {
        if (isSyncingRemote) return;

        setIsSyncingRemote(true);
        setRemoteSyncStatus(null);
        try {
            const res = await fetch(`${API_URL}/sync/push-remote`, {
                method: 'POST',
            });
            const data = await res.json();

            if (!res.ok) {
                throw new Error(data.detail || 'Failed to sync remote database');
            }

            setRemoteSyncStatus({
                tone: 'success',
                message: `Synced ${data.projects ?? 0} projects, ${data.project_records ?? 0} records, and ${data.project_record_translations ?? 0} translations to remote.`,
            });
        } catch (error) {
            console.error('Failed to sync remote database:', error);
            setRemoteSyncStatus({
                tone: 'error',
                message: error instanceof Error ? error.message : 'Failed to sync remote database',
            });
        } finally {
            setIsSyncingRemote(false);
        }
    };

    const handleUploadSuccess = (result: ProjectUploadResult) => {
        setIsProcessing(false);
        setProcessingProgress(null);
        setOverflowCounts(null);
        setRecords(result.records);
        selectDefaultTab(result.records);
        onProjectUpdate(project.id, {
            csv_filename: result.filename,
            updated_at: new Date().toISOString(),
        });
    };

    // ── Bulk delete with 20-second debounce ──
    const pendingDeleteIndicesRef = useRef<number[]>([]);
    const deleteSnapshotRef = useRef<StringRecord[] | null>(null);
    const deleteTimerRef = useRef<number | null>(null);
    const deleteFlushInFlightRef = useRef<Promise<boolean> | null>(null);
    const pendingRecordStateChangesRef = useRef<Map<string, PendingRecordStateChange>>(new Map());
    const recordStateTimerRef = useRef<number | null>(null);
    const recordStateFlushInFlightRef = useRef<Promise<boolean> | null>(null);

    const clearDeleteTimer = useCallback(() => {
        if (deleteTimerRef.current !== null) {
            window.clearTimeout(deleteTimerRef.current);
            deleteTimerRef.current = null;
        }
    }, []);

    const clearRecordStateTimer = useCallback(() => {
        if (recordStateTimerRef.current !== null) {
            window.clearTimeout(recordStateTimerRef.current);
            recordStateTimerRef.current = null;
        }
    }, []);

    const flushPendingDeletes = useCallback(async (): Promise<boolean> => {
        if (deleteFlushInFlightRef.current) {
            return deleteFlushInFlightRef.current;
        }

        const run = (async () => {
            const indices = Array.from(new Set(pendingDeleteIndicesRef.current));
            const snapshot = deleteSnapshotRef.current;
            pendingDeleteIndicesRef.current = [];
            deleteSnapshotRef.current = null;
            deleteTimerRef.current = null;

            if (indices.length === 0) return true;

            try {
                const res = await fetch(`${API_URL}/process/bulk-delete-csv-rows`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        project_id: project.id,
                        row_indices: indices
                    })
                });

                if (!res.ok) {
                    throw new Error('Failed to bulk delete CSV rows');
                }
                return true;
            } catch (error) {
                console.error('Bulk delete failed, reverting UI:', error);
                if (snapshot) {
                    setRecords(snapshot);
                }
                return false;
            }
        })();

        deleteFlushInFlightRef.current = run;
        try {
            return await run;
        } finally {
            if (deleteFlushInFlightRef.current === run) {
                deleteFlushInFlightRef.current = null;
            }
        }
    }, [project.id]);

    // Clean up the debounce timer + flush on unmount
    useEffect(() => {
        return () => {
            clearDeleteTimer();
            // Fire the pending deletes immediately on unmount
            void flushPendingDeletes();
        };
    }, [clearDeleteTimer, flushPendingDeletes]);

    const revertRecordStateChanges = useCallback((changes: PendingRecordStateChange[]) => {
        const previousStates = new Map(
            changes.map(change => [change.key, change.previousState])
        );
        setRecords(prev =>
            prev.map(record => {
                const previousState = previousStates.get(record.key);
                if (!previousState) {
                    return record;
                }
                return {
                    ...record,
                    is_junk: previousState.is_junk,
                    is_included_override: previousState.is_included_override,
                };
            })
        );
    }, []);

    const flushPendingRecordStateChanges = useCallback(async (): Promise<boolean> => {
        if (recordStateFlushInFlightRef.current) {
            return recordStateFlushInFlightRef.current;
        }

        const run = (async () => {
            const changes = Array.from(pendingRecordStateChangesRef.current.values());
            pendingRecordStateChangesRef.current.clear();
            clearRecordStateTimer();

            if (changes.length === 0) {
                return true;
            }

            const junkRecords = changes
                .filter(change => change.action === 'junk')
                .map(change => ({ key: change.key, source_content: change.source_content }));
            const includeRecords = changes
                .filter(change => change.action === 'include')
                .map(change => ({ key: change.key, source_content: change.source_content }));

            try {
                if (junkRecords.length > 0) {
                    const res = await fetch(`${API_URL}/projects/${project.id}/records/mark-junk-batch`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ records: junkRecords })
                    });
                    if (!res.ok) {
                        throw new Error('Failed to mark records as junk');
                    }
                }

                if (includeRecords.length > 0) {
                    const res = await fetch(`${API_URL}/projects/${project.id}/records/include-batch`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ records: includeRecords })
                    });
                    if (!res.ok) {
                        throw new Error('Failed to include junk records');
                    }
                }

                return true;
            } catch (error) {
                console.error('Failed to sync queued junk/include changes:', error);
                revertRecordStateChanges(changes);
                alert('Failed to save junk/include changes');
                return false;
            }
        })();

        recordStateFlushInFlightRef.current = run;
        try {
            return await run;
        } finally {
            if (recordStateFlushInFlightRef.current === run) {
                recordStateFlushInFlightRef.current = null;
            }
        }
    }, [clearRecordStateTimer, project.id, revertRecordStateChanges]);

    useEffect(() => {
        return () => {
            clearRecordStateTimer();
            void flushPendingRecordStateChanges();
        };
    }, [clearRecordStateTimer, flushPendingRecordStateChanges]);

    const queueRecordStateChange = useCallback((record: StringRecord, action: RecordStateAction) => {
        const currentPending = pendingRecordStateChangesRef.current.get(record.key);
        pendingRecordStateChangesRef.current.set(record.key, {
            key: record.key,
            source_content: record.source.content,
            action,
            previousState: currentPending?.previousState ?? {
                is_junk: record.is_junk,
                is_included_override: record.is_included_override,
            },
        });

        setRecords(prev =>
            prev.map(current => {
                if (current.key !== record.key) {
                    return current;
                }
                return {
                    ...current,
                    is_junk: action === 'junk',
                    is_included_override: action === 'include',
                };
            })
        );

        clearRecordStateTimer();
        if (pendingRecordStateChangesRef.current.size >= RECORD_STATE_BATCH_SIZE) {
            void flushPendingRecordStateChanges();
            return;
        }

        recordStateTimerRef.current = window.setTimeout(() => {
            void flushPendingRecordStateChanges();
        }, RECORD_STATE_BATCH_DELAY_MS);
    }, [clearRecordStateTimer, flushPendingRecordStateChanges]);

    const handleRemoveRecord = (record: StringRecord) => {
        const rowIndex = record.row_index;
        if (typeof rowIndex !== 'number' || rowIndex < 1) {
            console.warn('Cannot delete record: missing CSV row reference');
            return;
        }

        // Save a snapshot before the very first pending delete
        if (deleteSnapshotRef.current === null) {
            deleteSnapshotRef.current = records;
        }

        // Queue the row index for bulk deletion
        pendingDeleteIndicesRef.current.push(rowIndex);

        // Optimistically remove from UI immediately
        setRecords(prev => prev.filter(r => r.key !== record.key));

        // Reset the 20-second debounce timer
        clearDeleteTimer();
        deleteTimerRef.current = window.setTimeout(() => {
            void flushPendingDeletes();
        }, 20_000);
    };

    const handleMarkJunk = useCallback(async (record: StringRecord) => {
        try {
            queueRecordStateChange(record, 'junk');
        } catch (error) {
            console.error('Failed to mark record as junk:', error);
            alert('Failed to mark record as junk');
            throw error;
        }
    }, [queueRecordStateChange]);

    const handleIncludeJunk = useCallback(async (record: StringRecord) => {
        try {
            queueRecordStateChange(record, 'include');
        } catch (error) {
            console.error('Failed to include junk record:', error);
            alert('Failed to include junk record');
            throw error;
        }
    }, [queueRecordStateChange]);

    const computeOverflowCounts = (current: StringRecord[]) => {
        const counts: Record<string, number> = {};
        current.forEach(record => {
            const translations = record.translations || {};
            const count = Object.values(translations).filter(t => t.fit_state === 'none').length;
            counts[record.key] = count;
        });
        return counts;
    };

    const applyUpdates = (current: StringRecord[], updates: Array<{
        key: string;
        lang: string;
        translation: {
            text: string;
            fit_state: 'none' | 'fit' | 'not_fit';
            language_name: string;
        };
    }>) => {
        if (!updates.length) return current;
        const updatesByKey = new Map<string, Array<typeof updates[number]>>();
        updates.forEach(update => {
            const list = updatesByKey.get(update.key) || [];
            list.push(update);
            updatesByKey.set(update.key, list);
        });

        return current.map(record => {
            const recordUpdates = updatesByKey.get(record.key);
            if (!recordUpdates) return record;
            const newTranslations = { ...record.translations };
            recordUpdates.forEach(update => {
                newTranslations[update.lang] = {
                    text: update.translation.text,
                    fit_state: update.translation.fit_state,
                    language_name: update.translation.language_name
                };
            });
            return { ...record, translations: newTranslations };
        });
    };

    const saveResultsToDB = useCallback(async (finalRecords: StringRecord[]) => {
        if (!project.id) return;
        try {
            await fetch(`${API_URL}/process/save-results`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    project_id: project.id,
                    records: finalRecords,
                }),
            });
        } catch {
            // Non-critical: translations are still visible in the UI; they'll
            // just be re-translated next time instead of reused from the DB.
            console.warn('Failed to persist pipeline results to DB (non-fatal)');
        }
    }, [project.id]);

    const handleUpdateRecord = useCallback((
        updatedRecord: StringRecord,
        options?: { persist?: boolean }
    ) => {
        setRecords(prev => {
            const nextRecords = prev.map(r => r.key === updatedRecord.key ? updatedRecord : r);
            if (options?.persist) {
                void saveResultsToDB(nextRecords);
            }
            return nextRecords;
        });
    }, [saveResultsToDB]);

    const pollProcessStatus = async (taskId: string) => {
        try {
            const res = await fetch(`${API_URL}/process/${taskId}/status`);
            if (!res.ok) {
                throw new Error('Failed to fetch process status');
            }
            const data = await res.json();
            if (data.progress) {
                setProcessingProgress({
                    completed: data.progress.completed || 0,
                    total: data.progress.total || 0
                });
            }

            if (Array.isArray(data.snapshot)) {
                setRecords(prev => mergeProcessedRecords(prev, data.snapshot));
                setOverflowCounts(computeOverflowCounts(data.snapshot));
            }

            if (Array.isArray(data.updates) && data.updates.length > 0) {
                setRecords(prev => applyUpdates(prev, data.updates));
            }
            if (data.status === 'completed') {
                setRecords(prev => {
                    const merged = Array.isArray(data.result)
                        ? mergeProcessedRecords(prev, data.result)
                        : prev;
                    // Persist translations to DB so the next import reuses them
                    void saveResultsToDB(merged);
                    return merged;
                });
                setIsProcessing(false);
                setProcessingProgress(null);
                return;
            }

            if (data.status === 'failed') {
                setIsProcessing(false);
                setProcessingProgress(null);
                alert('Processing failed');
                return;
            }

            pollingTimeoutRef.current = window.setTimeout(() => {
                pollProcessStatus(taskId);
            }, 5000);
        } catch (error) {
            console.error('Failed to poll processing status:', error);
            setIsProcessing(false);
            setProcessingProgress(null);
            alert('Failed to process records');
        }
    };

    const startProcessing = async (languages: string[]) => {
        if (isProcessing || visibleRecords.length === 0 || languages.length === 0) return;

        // If row deletes are still debounced, flush them first so DB and UI are in sync.
        if (
            pendingDeleteIndicesRef.current.length > 0 ||
            deleteTimerRef.current !== null ||
            deleteFlushInFlightRef.current !== null
        ) {
            clearDeleteTimer();
            const deleteFlushOk = await flushPendingDeletes();
            if (!deleteFlushOk) {
                alert('Failed to sync pending row deletions. Please try again.');
                return;
            }
        }

        if (
            pendingRecordStateChangesRef.current.size > 0 ||
            recordStateTimerRef.current !== null ||
            recordStateFlushInFlightRef.current !== null
        ) {
            clearRecordStateTimer();
            const recordStateFlushOk = await flushPendingRecordStateChanges();
            if (!recordStateFlushOk) {
                alert('Failed to sync pending junk/include changes. Please try again.');
                return;
            }
        }

        setIsProcessing(true);
        setProcessingProgress({ completed: 0, total: 0 });
        setOverflowCounts(null);
        try {
            const res = await fetch(`${API_URL}/process/start`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    records: visibleRecords,
                    project_id: project.id,
                    languages,
                })
            });

            if (!res.ok) {
                throw new Error('Failed to start processing');
            }

            const data = await res.json();
            if (!data.task_id) {
                throw new Error('Missing task id');
            }

            await pollProcessStatus(data.task_id);
        } catch (error) {
            console.error('Failed to start processing:', error);
            setIsProcessing(false);
            setProcessingProgress(null);
            alert('Failed to start processing');
        }
    };

    const handleMergeAdhocRecord = async (adhocResult: AdhocResult) => {
        // Create new record from adhoc result
        const newRecord: StringRecord = {
            key: `adhoc_${Date.now()}`,
            source: {
                content: adhocResult.english
            },
            translations: {},
            is_junk: false,
            is_included_override: false,
        };

        // Add translations from adhoc result
        if (adhocResult.translations) {
            Object.keys(adhocResult.translations).forEach(lang => {
                const trans = adhocResult.translations[lang];
                newRecord.translations[lang] = {
                    text: trans.shortened,
                    fit_state: trans.fit_state,
                    language_name: trans.language_name || lang
                };
            });
        }

        // Append to project CSV
        try {
            const res = await fetch(`${API_URL}/process/append-csv-row`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    project_id: project.id,
                    value: adhocResult.english,
                    column: 'Text'
                })
            });

            if (!res.ok) {
                throw new Error(`Append CSV failed with status: ${res.status}`);
            }

            const data = await res.json();
            if (typeof data.row_index === 'number') {
                newRecord.row_index = data.row_index;
            }
            if (typeof data.key === 'string' && data.key) {
                newRecord.key = data.key;
            }

            // Add to records and persist the generated translations using the backend record key.
            setRecords(prev => {
                const nextRecords = [...prev, newRecord];
                void saveResultsToDB(nextRecords);
                return nextRecords;
            });

            // Switch to review tab
            setActiveTab('review');
        } catch (error) {
            console.error('Failed to append row to CSV:', error);
            alert('Failed to add record to project');
        }
    };

    return (
        <div className="min-h-screen bg-gradient-to-br from-slate-50 via-white to-slate-100">
            <div className="container mx-auto p-6 max-w-7xl">
                {/* Breadcrumb Header */}
                <div className="mb-6">
                    <Button
                        variant="ghost"
                        onClick={onBack}
                        className="mb-4 -ml-2"
                    >
                        <ArrowLeft className="h-4 w-4 mr-2" />
                        Back to Projects
                    </Button>

                    <div className="flex items-center gap-3 text-sm text-slate-600 mb-2">
                        <span>{user.display_name}</span>
                        <span>›</span>
                        <span>Projects</span>
                        <span>›</span>
                        <span className="text-slate-900 font-medium">{project.name}</span>
                    </div>

                    <h1 className="text-3xl font-bold text-slate-900 flex items-center gap-3">
                        <Layers className="h-8 w-8" />
                        {project.name}
                    </h1>
                </div>

                {/* Translation Mode */}
                <div className="mb-6 p-4 bg-white rounded-lg border border-slate-200">
                    <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                        <div className="flex-1">
                            <div className="space-y-3">
                                <label className="text-sm font-medium text-slate-700">
                                    Translation Mode
                                </label>
                                <div className="rounded-lg border-2 border-slate-900 bg-slate-50 p-4">
                                    <div className="mb-2 text-lg font-semibold text-slate-900">
                                        Google
                                    </div>
                                    <div className="text-sm text-slate-600">
                                        This workspace now runs on the Google-only translation flow.
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div className="lg:pl-6 lg:border-l lg:border-slate-200">
                            <div className="text-sm font-medium text-slate-700 mb-2">
                                Remote Sync
                            </div>
                            <Button
                                type="button"
                                variant="outline"
                                onClick={handleSyncToRemote}
                                disabled={isSyncingRemote}
                            >
                                {isSyncingRemote ? 'Syncing...' : 'Sync to Remote'}
                            </Button>
                            <p className="text-xs text-slate-500 mt-2 max-w-sm">
                                Pushes the current local database state to the configured remote database.
                            </p>
                            {remoteSyncStatus && (
                                <p
                                    className={`text-xs mt-2 max-w-sm ${
                                        remoteSyncStatus.tone === 'success'
                                            ? 'text-emerald-700'
                                            : 'text-red-600'
                                    }`}
                                >
                                    {remoteSyncStatus.message}
                                </p>
                            )}
                        </div>
                    </div>
                </div>

                {/* Tabs */}
                <div className="flex gap-2 mb-6 border-b border-slate-200">
                    <button
                        className={`px-6 py-3 font-medium transition-all ${activeTab === 'upload'
                            ? 'border-b-2 border-slate-900 text-slate-900'
                            : 'text-slate-600 hover:text-slate-900'
                            }`}
                        onClick={() => setActiveTab('upload')}
                    >
                        Upload CSV
                    </button>
                    <button
                        className={`px-6 py-3 font-medium transition-all ${activeTab === 'review'
                            ? 'border-b-2 border-slate-900 text-slate-900'
                            : 'text-slate-600 hover:text-slate-900'
                            }`}
                        onClick={() => setActiveTab('review')}
                        disabled={visibleRecords.length === 0}
                    >
                        Review ({visibleRecords.length})
                    </button>
                    <button
                        className={`px-6 py-3 font-medium transition-all ${activeTab === 'junk'
                            ? 'border-b-2 border-slate-900 text-slate-900'
                            : 'text-slate-600 hover:text-slate-900'
                            }`}
                        onClick={() => setActiveTab('junk')}
                        disabled={junkedRecords.length === 0}
                    >
                        Junk ({junkedRecords.length})
                    </button>
                    <button
                        className={`px-6 py-3 font-medium transition-all ${activeTab === 'single-string'
                            ? 'border-b-2 border-slate-900 text-slate-900'
                            : 'text-slate-600 hover:text-slate-900'
                            }`}
                        onClick={() => setActiveTab('single-string')}
                    >
                        Single String Translation
                    </button>
                </div>

                {/* Tab Content */}
                <div className="bg-white rounded-lg shadow-sm border border-slate-200 p-6">
                    {activeTab === 'upload' && (
                        <UploadView
                            projectId={project.id}
                            onUploadSuccess={handleUploadSuccess}
                        />
                    )}

                    {activeTab === 'review' && (
                        <ReviewView
                            records={visibleRecords}
                            onRemove={handleRemoveRecord}
                            onStartProcessing={startProcessing}
                            isProcessing={isProcessing}
                            onUpdateRecord={handleUpdateRecord}
                            onMarkJunk={handleMarkJunk}
                            projectId={project.id}
                            progress={processingProgress}
                            overflowCounts={overflowCounts}
                        />
                    )}

                    {activeTab === 'junk' && (
                        <JunkView
                            records={junkedRecords}
                            onIncludeRecord={handleIncludeJunk}
                        />
                    )}

                    {activeTab === 'single-string' && (
                        <AdhocView
                            onMergeToRecords={handleMergeAdhocRecord}
                        />
                    )}
                </div>
            </div>
        </div>
    );
}
