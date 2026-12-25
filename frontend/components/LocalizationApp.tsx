"use client"

import React, { useCallback, useEffect, useState } from 'react';
import { User, Project } from '@/types';
import UserSelector from './UserSelector';
import ProjectsView from './ProjectsView';
import ProjectWorkspace from './ProjectWorkspace';
import { API_URL } from '@/lib/api';

type AppView =
    | { type: 'user-selection' }
    | { type: 'projects'; user: User }
    | { type: 'workspace'; user: User; project: Project };

type LoadStatus = 'idle' | 'loading' | 'loaded' | 'error';

export default function LocalizationApp() {
    const [currentView, setCurrentView] = useState<AppView>({ type: 'user-selection' });
    const [users, setUsers] = useState<User[]>([]);
    const [usersLoadStatus, setUsersLoadStatus] = useState<LoadStatus>('idle');
    const [projectsByUser, setProjectsByUser] = useState<Record<string, Project[]>>({});
    const [projectLoadStatusByUser, setProjectLoadStatusByUser] = useState<Record<string, LoadStatus>>({});

    const loadUsers = useCallback(async () => {
        if (usersLoadStatus === 'loading' || usersLoadStatus === 'loaded') {
            return;
        }

        setUsersLoadStatus('loading');
        try {
            const res = await fetch(`${API_URL}/users`);
            if (!res.ok) {
                throw new Error('Failed to fetch users');
            }
            const data = await res.json();
            setUsers(data);
            setUsersLoadStatus('loaded');
        } catch (error) {
            console.error('Error fetching users:', error);
            alert('Failed to load users');
            setUsersLoadStatus('error');
        }
    }, [usersLoadStatus]);

    const loadProjects = useCallback(async (username: string) => {
        const currentStatus = projectLoadStatusByUser[username];
        if (currentStatus === 'loading' || currentStatus === 'loaded') {
            return;
        }

        setProjectLoadStatusByUser(prev => ({ ...prev, [username]: 'loading' }));
        try {
            const res = await fetch(`${API_URL}/users/${username}/projects`);
            if (!res.ok) {
                throw new Error('Failed to fetch projects');
            }
            const data = await res.json();
            setProjectsByUser(prev => ({ ...prev, [username]: data }));
            setProjectLoadStatusByUser(prev => ({ ...prev, [username]: 'loaded' }));
        } catch (error) {
            console.error('Error fetching projects:', error);
            alert('Failed to load projects');
            setProjectLoadStatusByUser(prev => ({ ...prev, [username]: 'error' }));
        }
    }, [projectLoadStatusByUser]);

    useEffect(() => {
        void loadUsers();
    }, [loadUsers]);

    const handleCreateProject = useCallback(async (username: string, name: string) => {
        const res = await fetch(`${API_URL}/users/${username}/projects`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name }),
        });

        if (!res.ok) {
            throw new Error('Failed to create project');
        }

        const newProject = await res.json();
        setProjectsByUser(prev => ({
            ...prev,
            [username]: [newProject, ...(prev[username] ?? [])],
        }));
        setProjectLoadStatusByUser(prev => ({ ...prev, [username]: 'loaded' }));
    }, []);

    const handleDeleteProject = useCallback(async (projectId: string) => {
        const res = await fetch(`${API_URL}/projects/${projectId}`, {
            method: 'DELETE',
        });

        if (!res.ok) {
            throw new Error('Failed to delete project');
        }

        setProjectsByUser(prev => {
            const nextEntries = Object.entries(prev).map(([username, projects]) => [
                username,
                projects.filter(project => project.id !== projectId),
            ] as const);
            return Object.fromEntries(nextEntries);
        });
    }, []);

    const handleProjectUpdate = useCallback((projectId: string, updates: Partial<Project>) => {
        setProjectsByUser(prev => {
            const nextEntries = Object.entries(prev).map(([username, projects]) => [
                username,
                projects.map(project => (
                    project.id === projectId
                        ? { ...project, ...updates }
                        : project
                )),
            ] as const);
            return Object.fromEntries(nextEntries);
        });

        setCurrentView(prev => {
            if (prev.type !== 'workspace' || prev.project.id !== projectId) {
                return prev;
            }
            return {
                ...prev,
                project: {
                    ...prev.project,
                    ...updates,
                },
            };
        });
    }, []);

    const handleUserSelect = (user: User) => {
        void loadProjects(user.username);
        setCurrentView({ type: 'projects', user });
    };

    const handleProjectSelect = (project: Project) => {
        if (currentView.type === 'projects') {
            setCurrentView({
                type: 'workspace',
                user: currentView.user,
                project
            });
        }
    };

    const handleBackToProjects = () => {
        if (currentView.type === 'workspace') {
            setCurrentView({
                type: 'projects',
                user: currentView.user
            });
        }
    };

    const handleBackToUserSelection = () => {
        setCurrentView({ type: 'user-selection' });
    };

    // Render based on current view
    if (currentView.type === 'user-selection') {
        return (
            <UserSelector
                users={users}
                isLoading={usersLoadStatus === 'idle' || usersLoadStatus === 'loading'}
                onUserSelect={handleUserSelect}
            />
        );
    }

    if (currentView.type === 'projects') {
        return (
            <ProjectsView
                user={currentView.user}
                projects={projectsByUser[currentView.user.username] ?? []}
                isLoading={
                    (projectLoadStatusByUser[currentView.user.username] ?? 'idle') === 'idle' ||
                    projectLoadStatusByUser[currentView.user.username] === 'loading'
                }
                onCreateProject={handleCreateProject}
                onDeleteProject={handleDeleteProject}
                onProjectSelect={handleProjectSelect}
                onBack={handleBackToUserSelection}
            />
        );
    }

    if (currentView.type === 'workspace') {
        return (
            <ProjectWorkspace
                user={currentView.user}
                project={currentView.project}
                onProjectUpdate={handleProjectUpdate}
                onBack={handleBackToProjects}
            />
        );
    }

    return null;
}
