"use client"

import React, { useState } from 'react';
import { User, Project } from '@/types';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Plus, FolderOpen, Trash2, ArrowLeft, Calendar, FileText } from 'lucide-react';
import CreateProjectModal from './CreateProjectModal';

interface ProjectsViewProps {
    user: User;
    projects: Project[];
    isLoading: boolean;
    onCreateProject: (username: string, name: string) => Promise<void>;
    onDeleteProject: (projectId: string) => Promise<void>;
    onProjectSelect: (project: Project) => void;
    onBack: () => void;
}

export default function ProjectsView({
    user,
    projects,
    isLoading,
    onCreateProject,
    onDeleteProject,
    onProjectSelect,
    onBack,
}: ProjectsViewProps) {
    const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
    const [isCreating, setIsCreating] = useState(false);
    const [deletingProjectId, setDeletingProjectId] = useState<string | null>(null);

    const handleCreateProject = async (name: string) => {
        setIsCreating(true);
        try {
            await onCreateProject(user.username, name);
            setIsCreateModalOpen(false);
        } catch (error) {
            console.error('Error creating project:', error);
            alert('Failed to create project');
        } finally {
            setIsCreating(false);
        }
    };

    const handleDeleteProject = async (projectId: string, e: React.MouseEvent) => {
        e.stopPropagation();

        if (!confirm('Are you sure you want to delete this project? This action cannot be undone.')) {
            return;
        }

        setDeletingProjectId(projectId);
        try {
            await onDeleteProject(projectId);
        } catch (error) {
            console.error('Error deleting project:', error);
            alert('Failed to delete project');
        } finally {
            setDeletingProjectId(null);
        }
    };

    const formatDate = (dateString: string) => {
        const date = new Date(dateString);
        return date.toLocaleDateString('en-US', {
            year: 'numeric',
            month: 'short',
            day: 'numeric'
        });
    };

    if (isLoading) {
        return (
            <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-50 via-white to-slate-100">
                <div className="text-center">
                    <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-slate-900 mx-auto mb-4"></div>
                    <p className="text-slate-600">Loading projects...</p>
                </div>
            </div>
        );
    }

    return (
        <div className="min-h-screen bg-gradient-to-br from-slate-50 via-white to-slate-100">
            <div className="container mx-auto p-6 max-w-7xl">
                {/* Header */}
                <div className="mb-8">
                    <Button
                        variant="ghost"
                        onClick={onBack}
                        className="mb-4 -ml-2"
                    >
                        <ArrowLeft className="h-4 w-4 mr-2" />
                        Switch User
                    </Button>

                    <div className="flex items-center justify-between">
                        <div>
                            <h1 className="text-4xl font-bold tracking-tight bg-gradient-to-r from-slate-900 via-slate-800 to-slate-700 bg-clip-text text-transparent">
                                {user.display_name}&rsquo;s Projects
                            </h1>
                            <p className="text-slate-600 text-lg mt-2">
                                Manage your localization projects
                            </p>
                        </div>
                        <Button
                            onClick={() => setIsCreateModalOpen(true)}
                            size="lg"
                            className="gap-2"
                        >
                            <Plus className="h-5 w-5" />
                            New Project
                        </Button>
                    </div>
                </div>

                {/* Projects Grid */}
                {projects.length === 0 ? (
                    <Card className="border-2 border-dashed border-slate-300 bg-slate-50/50">
                        <CardContent className="flex flex-col items-center justify-center py-16 text-center">
                            <FolderOpen className="h-16 w-16 text-slate-400 mb-4" />
                            <h3 className="text-xl font-semibold text-slate-900 mb-2">
                                No projects yet
                            </h3>
                            <p className="text-slate-600 mb-6 max-w-md">
                                Get started by creating your first localization project
                            </p>
                            <Button onClick={() => setIsCreateModalOpen(true)} size="lg">
                                <Plus className="h-5 w-5 mr-2" />
                                Create Your First Project
                            </Button>
                        </CardContent>
                    </Card>
                ) : (
                    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                        {projects.map((project) => (
                            <Card
                                key={project.id}
                                className="cursor-pointer transition-all duration-200 hover:shadow-xl hover:scale-105 border-slate-200 hover:border-slate-400 group"
                                onClick={() => onProjectSelect(project)}
                            >
                                <CardContent className="p-6">
                                    <div className="flex items-start justify-between mb-4">
                                        <div className="flex-1 min-w-0">
                                            <h3 className="text-lg font-semibold text-slate-900 mb-1 truncate group-hover:text-slate-700">
                                                {project.name}
                                            </h3>
                                            <div className="flex items-center gap-2 text-sm text-slate-500">
                                                <Calendar className="h-3 w-3" />
                                                <span>Updated {formatDate(project.updated_at)}</span>
                                            </div>
                                        </div>
                                        <Button
                                            variant="ghost"
                                            size="icon"
                                            className="h-8 w-8 opacity-0 group-hover:opacity-100 transition-opacity text-slate-400 hover:text-red-600 hover:bg-red-50"
                                            onClick={(e) => handleDeleteProject(project.id, e)}
                                            disabled={deletingProjectId === project.id}
                                        >
                                            {deletingProjectId === project.id ? (
                                                <div className="h-4 w-4 animate-spin rounded-full border-b-2 border-red-600"></div>
                                            ) : (
                                                <Trash2 className="h-4 w-4" />
                                            )}
                                        </Button>
                                    </div>

                                    <div className="flex items-center gap-3 text-sm">
                                        <Badge variant="outline" className="font-normal">
                                            <FileText className="h-3 w-3 mr-1" />
                                            {project.record_count} records
                                        </Badge>
                                        <Badge variant="outline" className="font-normal">
                                            Google
                                        </Badge>
                                        {project.csv_filename && (
                                            <Badge variant="secondary" className="font-normal truncate max-w-[150px]">
                                                {project.csv_filename}
                                            </Badge>
                                        )}
                                    </div>
                                </CardContent>
                            </Card>
                        ))}
                    </div>
                )}
            </div>

            {/* Create Project Modal */}
            <CreateProjectModal
                isOpen={isCreateModalOpen}
                onClose={() => setIsCreateModalOpen(false)}
                onCreate={handleCreateProject}
                isCreating={isCreating}
            />
        </div>
    );
}
