import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { ConfigurationRequiredPage } from '@/pages/ConfigurationRequiredPage';
import { BookOpen } from 'lucide-react';

describe('EmptyState', () => {
  it('explains why there is no content and renders an optional action', () => {
    render(
      <EmptyState
        icon={BookOpen}
        title="No study activity yet"
        description="Nothing has been recorded for your account."
        action={<button type="button">Get started</button>}
      />,
    );

    expect(screen.getByText('No study activity yet')).toBeInTheDocument();
    expect(screen.getByText('Nothing has been recorded for your account.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Get started' })).toBeInTheDocument();
  });
});

describe('ErrorState', () => {
  it('shows the error message and invokes retry when clicked', async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();

    render(<ErrorState message="The API did not respond." onRetry={onRetry} />);

    expect(screen.getByRole('alert')).toHaveTextContent('The API did not respond.');
    await user.click(screen.getByRole('button', { name: /try again/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('omits the retry button when no handler is provided', () => {
    render(<ErrorState message="Something failed." />);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});

describe('ConfigurationRequiredPage', () => {
  it('tells the user which environment variables are missing', () => {
    render(<ConfigurationRequiredPage />);
    expect(
      screen.getByRole('heading', { name: /supabase authentication needs to be configured/i }),
    ).toBeInTheDocument();
    expect(screen.getByText(/VITE_SUPABASE_URL/)).toBeInTheDocument();
    expect(screen.getByText(/VITE_SUPABASE_ANON_KEY/)).toBeInTheDocument();
    // It must not offer a fake login form when auth cannot work.
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });
});
