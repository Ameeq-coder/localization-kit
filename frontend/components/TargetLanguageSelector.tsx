"use client"

import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { Checkbox } from '@/components/ui/checkbox';
import { cn } from '@/lib/utils';
import { TARGET_LANGUAGE_OPTIONS } from '@/lib/languages';

interface TargetLanguageSelectorProps {
    selectedLanguages: string[];
    onChange: (languages: string[]) => void;
    disabled?: boolean;
    className?: string;
}

export default function TargetLanguageSelector({
    selectedLanguages,
    onChange,
    disabled = false,
    className,
}: TargetLanguageSelectorProps) {
    const [isOpen, setIsOpen] = useState(false);
    const dropdownRef = useRef<HTMLDivElement>(null);
    const allSelected = selectedLanguages.length === TARGET_LANGUAGE_OPTIONS.length;
    const someSelected = selectedLanguages.length > 0 && !allSelected;

    useEffect(() => {
        const handleClickOutside = (event: MouseEvent) => {
            if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
                setIsOpen(false);
            }
        };

        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, []);

    const toggleAll = () => {
        onChange(allSelected ? [] : TARGET_LANGUAGE_OPTIONS.map(language => language.code));
    };

    const toggleLanguage = (code: string) => {
        onChange(
            selectedLanguages.includes(code)
                ? selectedLanguages.filter(selectedCode => selectedCode !== code)
                : [...selectedLanguages, code]
        );
    };

    return (
        <div className={cn('relative', className)} ref={dropdownRef}>
            <label className="mb-1 block text-sm font-medium text-slate-700">Target Languages</label>
            <button
                type="button"
                onClick={() => setIsOpen(open => !open)}
                disabled={disabled}
                aria-haspopup="listbox"
                aria-expanded={isOpen}
                className="flex w-full items-center justify-between rounded-md border bg-white px-3 py-2 text-left hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
                <span className="text-sm">
                    {allSelected
                        ? 'All Languages'
                        : `${selectedLanguages.length} language${selectedLanguages.length === 1 ? '' : 's'} selected`}
                </span>
                <ChevronDown className={cn('h-4 w-4 transition-transform', isOpen && 'rotate-180')} />
            </button>

            {isOpen && !disabled && (
                <div className="absolute z-20 mt-1 max-h-64 w-full min-w-64 overflow-y-auto rounded-md border bg-white shadow-lg">
                    <div className="sticky top-0 border-b bg-white p-2">
                        <label className="flex w-full cursor-pointer items-center gap-2 rounded p-2 hover:bg-slate-50">
                            <Checkbox
                                checked={allSelected}
                                onCheckedChange={toggleAll}
                                aria-label="Select all target languages"
                                className={cn(someSelected && 'outline outline-1 outline-slate-400')}
                            />
                            <span className="text-sm font-medium">Select All</span>
                        </label>
                    </div>
                    <div className="p-2">
                        {TARGET_LANGUAGE_OPTIONS.map(language => (
                            <label
                                key={language.code}
                                className="flex w-full cursor-pointer items-center gap-2 rounded p-2 hover:bg-slate-50"
                            >
                                <Checkbox
                                    checked={selectedLanguages.includes(language.code)}
                                    onCheckedChange={() => toggleLanguage(language.code)}
                                    aria-label={`Select ${language.name}`}
                                />
                                <span className="text-sm">{language.name}</span>
                            </label>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}
