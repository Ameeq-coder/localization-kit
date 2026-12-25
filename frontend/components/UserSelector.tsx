"use client"

import React, { useState } from 'react';
import { User } from '@/types';
import { Card, CardContent } from '@/components/ui/card';
import { cn } from '@/lib/utils';

interface UserSelectorProps {
    users: User[];
    isLoading: boolean;
    onUserSelect: (user: User) => void;
}

export default function UserSelector({
    users,
    isLoading,
    onUserSelect,
}: UserSelectorProps) {
    const [selectedUsername, setSelectedUsername] = useState<string | null>(null);

    const handleUserClick = (user: User) => {
        setSelectedUsername(user.username);
        // Add slight delay for visual feedback
        setTimeout(() => {
            onUserSelect(user);
        }, 200);
    };

    const getInitials = (displayName: string) => {
        return displayName
            .split(' ')
            .map(n => n[0])
            .join('')
            .toUpperCase()
            .slice(0, 2);
    };

    const getColorForUser = (username: string) => {
        const colors = [
            'bg-blue-600',
            'bg-purple-600',
            'bg-green-600',
            'bg-orange-600',
            'bg-pink-600',
            'bg-teal-600'
        ];
        const index = username.charCodeAt(0) % colors.length;
        return colors[index];
    };

    if (isLoading) {
        return (
            <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-50 via-white to-slate-100">
                <div className="text-center">
                    <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-slate-900 mx-auto mb-4"></div>
                    <p className="text-slate-600">Loading users...</p>
                </div>
            </div>
        );
    }

    return (
        <div className="min-h-screen bg-gradient-to-br from-slate-50 via-white to-slate-100 flex items-center justify-center p-6">
            <div className="w-full max-w-4xl">
                {/* Header */}
                <div className="text-center mb-12">
                    <h1 className="text-5xl font-bold tracking-tight bg-gradient-to-r from-slate-900 via-slate-800 to-slate-700 bg-clip-text text-transparent mb-4">
                        Welcome to Localization AI
                    </h1>
                    <p className="text-slate-600 text-lg">
                        Select your profile to continue
                    </p>
                </div>

                {/* User Grid */}
                <div className="grid grid-cols-2 md:grid-cols-3 gap-6">
                    {users.map((user) => (
                        <Card
                            key={user.username}
                            className={cn(
                                "cursor-pointer transition-all duration-200 hover:shadow-xl hover:scale-105 border-2",
                                selectedUsername === user.username
                                    ? "border-slate-900 shadow-xl scale-105"
                                    : "border-slate-200 hover:border-slate-400"
                            )}
                            onClick={() => handleUserClick(user)}
                        >
                            <CardContent className="p-8 flex flex-col items-center justify-center text-center">
                                {/* Avatar */}
                                <div className={cn(
                                    "w-20 h-20 rounded-full flex items-center justify-center text-white text-2xl font-bold mb-4 shadow-lg",
                                    getColorForUser(user.username)
                                )}>
                                    {getInitials(user.display_name)}
                                </div>

                                {/* Name */}
                                <h3 className="text-xl font-semibold text-slate-900 mb-1">
                                    {user.display_name}
                                </h3>
                                <p className="text-sm text-slate-500">
                                    @{user.username}
                                </p>
                            </CardContent>
                        </Card>
                    ))}
                </div>
            </div>
        </div>
    );
}
