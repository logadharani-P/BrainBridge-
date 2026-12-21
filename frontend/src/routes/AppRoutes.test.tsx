import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AppRoutes } from '@/routes/AppRoutes';

const authState = {
  configured: true,
  initializing: false,
  session: null as null | { access_token: string; user: { id: string; email: string } },
  userId: null as string | null,
  userEmail: null as string | null,
  signIn: vi.fn(),
  signUp: vi.fn(),
  signOut: vi.fn(),
  requestPasswordReset: vi.fn(),
  updatePassword: vi.fn(),
};

vi.mock('@/context/AuthContext', () => ({
  useAuth: () => authState,
}));

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

describe('route protection', () => {
  beforeEach(() => {
    authState.configured = true;
    authState.initializing = false;
    authState.session = null;
    authState.userId = null;
    authState.userEmail = null;
  });

  it('shows the configuration screen when Supabase is not configured', () => {
    authState.configured = false;
    renderAt('/');
    expect(
      screen.getByRole('heading', { name: /supabase authentication needs to be configured/i }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /welcome back/i })).not.toBeInTheDocument();
  });

  it('shows a loader while the session is being restored', () => {
    authState.initializing = true;
    renderAt('/');
    expect(screen.getByRole('status')).toHaveTextContent(/checking your session/i);
  });

  it('redirects unauthenticated visitors away from the dashboard', () => {
    renderAt('/');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /hello,/i })).not.toBeInTheDocument();
  });

  it('redirects unauthenticated visitors away from private module routes', () => {
    renderAt('/settings');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/books');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/videos');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/saved');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/history');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/assessments');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/assessments/assessment-1');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/assessments/assessment-1/results/attempt-1');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/gamification');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
    cleanup();
    renderAt('/study-plan');
    expect(screen.getByRole('heading', { name: /welcome back/i })).toBeInTheDocument();
  });

  it('allows unauthenticated visitors to reach registration', () => {
    renderAt('/register');
    expect(screen.getByRole('heading', { name: /create your account/i })).toBeInTheDocument();
  });

  it('renders a not-found page for unknown routes', () => {
    renderAt('/this-route-does-not-exist');
    expect(screen.getByRole('heading', { name: /page not found/i })).toBeInTheDocument();
  });
});
