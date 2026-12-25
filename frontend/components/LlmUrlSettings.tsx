"use client"

import React, { useState } from 'react';
import { Project } from '@/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { API_URL } from '@/lib/api';

interface LlmUrlSettingsProps {
    project: Project;
    onProjectUpdate: (projectId: string, updates: Partial<Project>) => void;
}

export default function LlmUrlSettings({
    project,
    onProjectUpdate,
}: LlmUrlSettingsProps) {
    const [llmUrl, setLlmUrl] = useState<string>(project.llm_url ?? '');
    const [isSavingLlmUrl, setIsSavingLlmUrl] = useState(false);

    const handleSaveLlmUrl = async () => {
        if (isSavingLlmUrl) return;
        setIsSavingLlmUrl(true);
        try {
            const res = await fetch(`${API_URL}/projects/${project.id}/llm-url`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ llm_url: llmUrl }),
            });

            if (!res.ok) {
                throw new Error('Failed to update LLM URL');
            }

            const data = await res.json();
            setLlmUrl(data.llm_url ?? '');
            onProjectUpdate(project.id, {
                llm_url: data.llm_url ?? null,
                updated_at: new Date().toISOString(),
            });
        } catch (error) {
            console.error('Failed to update LLM URL:', error);
            alert('Failed to update LLM URL');
        } finally {
            setIsSavingLlmUrl(false);
        }
    };

    return (
        <div className="mt-4">
            <label className="text-sm font-medium text-slate-700">
                LLM API URL
            </label>
            <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
                <Input
                    value={llmUrl}
                    onChange={(event) => setLlmUrl(event.target.value)}
                    placeholder="http://localhost:1234/v1/chat/completions"
                    className="flex-1"
                    disabled={isSavingLlmUrl}
                />
                <Button
                    type="button"
                    variant="outline"
                    onClick={handleSaveLlmUrl}
                    disabled={isSavingLlmUrl}
                >
                    {isSavingLlmUrl ? 'Saving...' : 'Save URL'}
                </Button>
            </div>
            <p className="mt-2 text-xs text-slate-500">
                Hidden settings preserved for future non-default translation experiments.
            </p>
        </div>
    );
}
