import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ThemeProvider } from '@/context/ThemeContext';
import { ToastProvider } from '@/context/ToastContext';
import { AppRoutes } from '@/routes/AppRoutes';
import type { Profile } from '@/types/api';

const apiMocks = vi.hoisted(() => ({
  listSavedResources: vi.fn(),
  getRecommendations: vi.fn(),
  listResourceHistory: vi.fn(),
}));

vi.mock('@/services/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/services/api')>();
  return {
    ...actual,
    api: {
      ...actual.api,
      ...apiMocks,
    },
  };
});

vi.mock('@/context/AuthContext', () => ({
  useAuth: () => ({
    configured: true,
    initializing: false,
    session: { access_token: 'test-token', user: { id: 'user-1', email: 'meera@example.edu' } },
    userId: 'user-1',
    userEmail: 'meera@example.edu',
    signIn: vi.fn(),
    signUp: vi.fn(),
    signOut: vi.fn(),
    requestPasswordReset: vi.fn(),
    updatePassword: vi.fn(),
  }),
}));

const profile: Profile = {
  id: 'profile-1',
  email: 'meera@example.edu',
  full_name: 'Meera Raman',
  academic_level: 'undergraduate',
  programme: 'Computer Science and Engineering',
  current_year: 2,
  current_semester: 4,
  preferred_language: 'en',
  learning_style: 'visual',
  onboarding_completed: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
  interests: [],
};

vi.mock('@/hooks/useProfile', () => ({
  useProfile: () => ({
    data: profile,
    isLoading: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  }),
}));

function renderAt(path: string) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ThemeProvider>
        <ToastProvider>
          <QueryClientProvider client={queryClient}>
            <AppRoutes />
          </QueryClientProvider>
        </ToastProvider>
      </ThemeProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.listSavedResources.mockResolvedValue({
    items: [],
    total: 0,
    limit: 50,
    offset: 0,
  });
  apiMocks.getRecommendations.mockResolvedValue({
    media_type: 'books',
    limit: 6,
    interests: [],
    basis: [],
    activity: [],
    books: [],
    videos: [],
    message: null,
  });
  apiMocks.listResourceHistory.mockResolvedValue({
    items: [],
    total: 0,
    limit: 20,
    offset: 0,
  });
});

describe('resource routes inside the authenticated app shell', () => {
  it.each([
    ['/books', 'Discover Books'],
    ['/videos', 'Learn Through Videos'],
    ['/saved', 'Saved Library'],
    ['/history', 'Resource History'],
  ])('renders %s with the real page inside the app layout', async (path, heading) => {
    renderAt(path);

    expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument();
    // Sidebar/topbar shell is preserved around resource pages.
    expect(screen.getByRole('button', { name: 'Switch to dark theme' })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Discover Books' }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: 'Resource History' }).length).toBeGreaterThan(0);
  });
});
