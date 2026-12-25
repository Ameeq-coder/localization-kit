"use client"

import React, { useState } from 'react';
import { ProjectUploadResult } from '@/types';
import { Button } from '@/components/ui/button';
import { Upload, FileText, FolderArchive } from 'lucide-react';
import { API_URL } from '@/lib/api';

interface UploadViewProps {
    projectId: string;
    onUploadSuccess: (result: ProjectUploadResult) => void;
}

type UploadMode = 'csv' | 'xcode';

export default function UploadView({ projectId, onUploadSuccess }: UploadViewProps) {
    const [isUploading, setIsUploading] = useState(false);
    const [selectedFile, setSelectedFile] = useState<File | null>(null);
    const [uploadMode, setUploadMode] = useState<UploadMode>('csv');

    const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
        if (e.target.files && e.target.files.length > 0) {
            const file = e.target.files[0];
            setSelectedFile(file);

            // Auto-detect mode from extension
            if (file.name.toLowerCase().endsWith('.zip')) {
                setUploadMode('xcode');
            } else if (file.name.toLowerCase().endsWith('.csv')) {
                setUploadMode('csv');
            }
        }
    };

    const handleUpload = async () => {
        if (!selectedFile) return;

        setIsUploading(true);

        try {
            const formData = new FormData();
            formData.append('file', selectedFile);

            const endpoint = uploadMode === 'xcode'
                ? `${API_URL}/projects/${projectId}/upload-xcode`
                : `${API_URL}/projects/${projectId}/upload-csv`;

            const res = await fetch(endpoint, {
                method: 'POST',
                body: formData
            });

            if (!res.ok) {
                const error = await res.json();
                throw new Error(error.detail || 'Upload failed');
            }

            const data = await res.json();

            // Pass records to parent
            onUploadSuccess({
                filename: data.filename,
                record_count: data.record_count ?? 0,
                records: data.records || [],
            });

            setSelectedFile(null);
        } catch (error) {
            console.error('Upload error:', error);
            alert(`Upload failed: ${error instanceof Error ? error.message : 'Unknown error'}`);
        } finally {
            setIsUploading(false);
        }
    };

    const acceptTypes = uploadMode === 'xcode' ? '.zip' : '.csv';
    const inputId = 'file-upload';

    return (
        <div className="max-w-2xl mx-auto">
            <div className="text-center mb-8">
                <h2 className="text-2xl font-bold text-slate-900 mb-2">Import Strings</h2>
                <p className="text-slate-600">
                    Upload a CSV file or a zipped Xcode project to extract localization strings
                </p>
            </div>

            {/* Mode Toggle */}
            <div className="flex justify-center gap-2 mb-6">
                <Button
                    variant={uploadMode === 'csv' ? 'default' : 'outline'}
                    size="sm"
                    onClick={() => { setUploadMode('csv'); setSelectedFile(null); }}
                >
                    <FileText className="h-4 w-4 mr-2" />
                    CSV File
                </Button>
                <Button
                    variant={uploadMode === 'xcode' ? 'default' : 'outline'}
                    size="sm"
                    onClick={() => { setUploadMode('xcode'); setSelectedFile(null); }}
                >
                    <FolderArchive className="h-4 w-4 mr-2" />
                    Xcode Project (.zip)
                </Button>
            </div>

            <div className="border-2 border-dashed border-slate-300 rounded-lg p-12 text-center bg-slate-50/50 hover:bg-slate-100/50 transition-colors">
                {selectedFile ? (
                    <div className="space-y-4">
                        {uploadMode === 'xcode' ? (
                            <FolderArchive className="h-16 w-16 text-slate-600 mx-auto" />
                        ) : (
                            <FileText className="h-16 w-16 text-slate-600 mx-auto" />
                        )}
                        <div>
                            <p className="font-medium text-slate-900">{selectedFile.name}</p>
                            <p className="text-sm text-slate-500">
                                {(selectedFile.size / 1024).toFixed(2)} KB
                            </p>
                        </div>
                        <div className="flex gap-2 justify-center">
                            <Button
                                onClick={handleUpload}
                                disabled={isUploading}
                                size="lg"
                            >
                                {isUploading
                                    ? (uploadMode === 'xcode' ? 'Extracting Strings...' : 'Uploading...')
                                    : (uploadMode === 'xcode' ? 'Extract & Import' : 'Upload & Process')}
                            </Button>
                            <Button
                                variant="outline"
                                onClick={() => setSelectedFile(null)}
                                disabled={isUploading}
                                size="lg"
                            >
                                Cancel
                            </Button>
                        </div>
                    </div>
                ) : (
                    <div className="space-y-4">
                        <Upload className="h-16 w-16 text-slate-400 mx-auto" />
                        <div>
                            <input
                                id={inputId}
                                type="file"
                                accept={acceptTypes}
                                onChange={handleFileSelect}
                                className="hidden"
                            />
                            <Button
                                size="lg"
                                type="button"
                                onClick={() => document.getElementById(inputId)?.click()}
                            >
                                <Upload className="h-5 w-5 mr-2" />
                                {uploadMode === 'xcode' ? 'Choose Xcode Project (.zip)' : 'Choose CSV File'}
                            </Button>
                        </div>
                        <p className="text-sm text-slate-500">
                            {uploadMode === 'xcode'
                                ? 'Select a zipped Xcode project folder to extract strings from .swift files'
                                : 'Select a CSV file to upload and process'}
                        </p>
                    </div>
                )}
            </div>

            <div className="mt-8 p-4 bg-blue-50 border border-blue-200 rounded-lg">
                {uploadMode === 'xcode' ? (
                    <>
                        <h3 className="font-semibold text-blue-900 mb-2">Xcode Project Requirements:</h3>
                        <ul className="text-sm text-blue-800 space-y-1 list-disc list-inside">
                            <li>Zip your Xcode project folder before uploading</li>
                            <li>All <code>.swift</code> files will be scanned for string literals</li>
                            <li>Duplicate strings across files are automatically merged</li>
                            <li>Empty strings and non-text identifiers are filtered out</li>
                        </ul>
                    </>
                ) : (
                    <>
                        <h3 className="font-semibold text-blue-900 mb-2">CSV Format Requirements:</h3>
                        <ul className="text-sm text-blue-800 space-y-1 list-disc list-inside">
                            <li>Must contain a &quot;Text&quot; column with source strings</li>
                            <li>UTF-8 encoding recommended</li>
                            <li>First row should be the header</li>
                        </ul>
                    </>
                )}
            </div>
        </div>
    );
}
