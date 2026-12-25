"use client"

import React, { useState } from 'react';
import { ArchiveRestore, AlertCircle } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { StringRecord } from '@/types';

interface JunkViewProps {
    records: StringRecord[];
    onIncludeRecord: (record: StringRecord) => Promise<void>;
}

export default function JunkView({ records, onIncludeRecord }: JunkViewProps) {
    const [includingKeys, setIncludingKeys] = useState<Record<string, boolean>>({});

    const handleInclude = async (record: StringRecord) => {
        setIncludingKeys((prev) => ({ ...prev, [record.key]: true }));
        try {
            await onIncludeRecord(record);
        } finally {
            setIncludingKeys((prev) => ({ ...prev, [record.key]: false }));
        }
    };

    if (records.length === 0) {
        return (
            <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-10 text-center">
                <p className="text-sm font-medium text-slate-700">No junk strings in this project.</p>
                <p className="mt-2 text-sm text-slate-500">
                    Strings marked as junk globally will appear here when they are extracted for this project.
                </p>
            </div>
        );
    }

    return (
        <div className="space-y-6">
            <div className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary" className="text-sm">
                    {records.length} Junk Strings
                </Badge>
                <Badge variant="outline" className="text-sm border-amber-200 bg-amber-50 text-amber-700">
                    Hidden from review, pipeline, and export by default
                </Badge>
            </div>

            <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-4 text-sm text-amber-900">
                <div className="flex items-start gap-2">
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                    <p>
                        These strings are globally marked as junk. Use <span className="font-medium">Include in Project</span> if a
                        specific string is valid for this project only.
                    </p>
                </div>
            </div>

            <div className="grid gap-4">
                {records.map((record) => {
                    const isIncluding = includingKeys[record.key] || false;
                    const translationCount = Object.keys(record.translations || {}).length;

                    return (
                        <Card key={record.key} className="border-amber-200 bg-white p-4 shadow-sm">
                            <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                                <div className="space-y-2">
                                    <div className="text-base font-semibold text-slate-900">
                                        {record.source.content}
                                    </div>
                                    <div className="flex flex-wrap items-center gap-2">
                                        {typeof record.row_index === 'number' && record.row_index >= 0 && (
                                            <Badge variant="secondary" className="bg-slate-100 text-slate-600">
                                                Row {record.row_index}
                                            </Badge>
                                        )}
                                        <Badge variant="outline" className="border-slate-200 text-slate-600">
                                            {translationCount} translations
                                        </Badge>
                                    </div>
                                </div>

                                <Button
                                    type="button"
                                    variant="outline"
                                    className="border-slate-300"
                                    onClick={() => void handleInclude(record)}
                                    disabled={isIncluding}
                                >
                                    <ArchiveRestore className="mr-2 h-4 w-4" />
                                    {isIncluding ? 'Including...' : 'Include in Project'}
                                </Button>
                            </div>
                        </Card>
                    );
                })}
            </div>
        </div>
    );
}
