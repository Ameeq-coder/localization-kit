"use client"

import React, { useState, useEffect } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { API_URL } from '@/lib/api';
import { AdhocResult } from '@/types';
import TargetLanguageSelector from './TargetLanguageSelector';
import { ALL_TARGET_LANGUAGE_CODES } from '@/lib/languages';

interface AdhocViewProps {
    onMergeToRecords?: (adhocResult: AdhocResult) => Promise<void> | void;
}

export default function AdhocView({ onMergeToRecords }: AdhocViewProps) {
    const [adhocText, setAdhocText] = useState('');
    const [selectedLanguages, setSelectedLanguages] = useState<string[]>([...ALL_TARGET_LANGUAGE_CODES]);
    const [isAdhocProcessing, setIsAdhocProcessing] = useState(false);
    const [adhocResult, setAdhocResult] = useState<AdhocResult | null>(null);
    const [adhocTaskId, setAdhocTaskId] = useState<string | null>(null);
    const [isMerging, setIsMerging] = useState(false);

    // Polling for Ad-hoc progress
    useEffect(() => {
        if (!adhocTaskId || !isAdhocProcessing) return;

        const interval = setInterval(async () => {
            try {
                const res = await fetch(`${API_URL}/process/${adhocTaskId}/status`);
                if (!res.ok) return;

                const data = await res.json();

                if (data.status === 'completed') {
                    setIsAdhocProcessing(false);
                    setAdhocResult(data.result);
                    setAdhocTaskId(null);
                } else if (data.status === 'failed') {
                    setIsAdhocProcessing(false);
                    setAdhocTaskId(null);
                }
            } catch (error) {
                console.error("Ad-hoc polling error:", error);
            }
        }, 1000);

        return () => clearInterval(interval);
    }, [adhocTaskId, isAdhocProcessing]);

    const handleAdhocSubmit = async () => {
        if (!adhocText) return;
        if (selectedLanguages.length === 0) {
            alert('Please select at least one language');
            return;
        }

        setIsAdhocProcessing(true);
        setAdhocResult(null);
        try {
            const res = await fetch(`${API_URL}/process/adhoc`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    text: adhocText,
                    languages: selectedLanguages
                }),
            });
            const data = await res.json();
            setAdhocTaskId(data.task_id);
        } catch (error) {
            console.error('Ad-hoc processing failed:', error);
            setIsAdhocProcessing(false);
        }
    };

    const handleMerge = async () => {
        if (!onMergeToRecords || !adhocResult) return;
        setIsMerging(true);
        try {
            await onMergeToRecords(adhocResult);
            setAdhocResult(null);
            setAdhocText('');
        } catch (error) {
            console.error('Merge to records failed:', error);
            alert('Failed to merge to records');
        } finally {
            setIsMerging(false);
        }
    };

    return (
        <Card>
            <CardHeader>
                <CardTitle>Single String Translation</CardTitle>
            </CardHeader>
            <CardContent>
                <div className="space-y-6">
                    <div>
                        <label className="block text-sm font-medium mb-1">English Text</label>
                        <Input
                            value={adhocText}
                            onChange={(e) => setAdhocText(e.target.value)}
                            placeholder="Enter text to translate..."
                        />
                    </div>

                </div>

                <TargetLanguageSelector
                    selectedLanguages={selectedLanguages}
                    onChange={setSelectedLanguages}
                    disabled={isAdhocProcessing}
                />

                <Button
                    onClick={handleAdhocSubmit}
                    disabled={!adhocText || isAdhocProcessing || selectedLanguages.length === 0}
                    className="w-full"
                >
                    {isAdhocProcessing ? 'Processing...' : 'Process String'}
                </Button>

                {adhocResult && (
                    <div className="mt-6 space-y-4">
                        <h3 className="font-medium border-b pb-2">Results for: &quot;{adhocResult.english}&quot;</h3>
                        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                            {Object.entries(adhocResult.translations).map(([lang, data]) => (
                                <div
                                    key={lang}
                                    className="p-4 border rounded-xl bg-white shadow-sm hover:shadow-md transition-all duration-200 flex flex-col justify-between"
                                >
                                    <div>
                                        <div className="flex items-center justify-between mb-3">
                                            <div className="font-semibold text-slate-900">{data.language_name}</div>
                                            <div className={cn(
                                                "text-[10px] font-bold px-2 py-1 rounded-full uppercase tracking-wider",
                                                data.fit_state === 'fit'
                                                    ? "bg-green-100 text-green-700"
                                                    : data.fit_state === 'not_fit'
                                                        ? "bg-red-100 text-red-700"
                                                        : "bg-amber-100 text-amber-700"
                                            )}>
                                                {data.fit_state === 'fit' ? 'Fit' : data.fit_state === 'not_fit' ? 'Not Fit' : 'None'}
                                            </div>
                                        </div>
                                        <div className="text-slate-500 text-xs mb-1.5">Original</div>
                                        <div className="text-slate-600 text-sm mb-3 bg-slate-50 p-2 rounded border border-slate-100">
                                            {data.original}
                                        </div>
                                        <div className="text-slate-500 text-xs mb-1.5">Translation</div>
                                    </div>
                                    <div className={cn(
                                        "font-medium text-sm p-2 rounded border",
                                        data.fit_state === 'fit'
                                            ? "bg-green-50/50 border-green-100 text-green-900"
                                            : data.fit_state === 'not_fit'
                                                ? "bg-red-50/50 border-red-100 text-red-900"
                                                : "bg-amber-50/50 border-amber-100 text-amber-900"
                                    )}>
                                        {data.shortened}
                                    </div>
                                </div>
                            ))}
                        </div>
                        {onMergeToRecords && (
                            <div className="mt-4 flex justify-end">
                                <Button
                                    onClick={handleMerge}
                                    variant="default"
                                    disabled={isMerging}
                                >
                                    {isMerging ? 'Merging...' : 'Merge to Records'}
                                </Button>
                            </div>
                        )}
                    </div>
                )}
            </CardContent>
        </Card >
    );
}
//helloooo
