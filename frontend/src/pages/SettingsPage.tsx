import { Link } from 'react-router-dom';
import { LogOut, Moon, Sun } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { useAuth } from '@/context/AuthContext';
import { useTheme } from '@/context/ThemeContext';
import { useProfile } from '@/hooks/useProfile';
import { labelFor, LANGUAGES } from '@/utils/options';

export function SettingsPage() {
  const { userEmail, signOut } = useAuth();
  const { theme, setTheme } = useTheme();
  const { data: profile } = useProfile();

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-fg">Settings</h1>
        <p className="mt-1 text-sm text-muted">Appearance, account, and preferences.</p>
      </div>

      <Card>
        <CardHeader title="Appearance" description="Choose how BrainBridge looks on this device." />
        <div className="grid gap-3 sm:grid-cols-2">
          {(
            [
              { value: 'light', label: 'Light', icon: Sun, description: 'Bright surfaces for daytime study.' },
              { value: 'dark', label: 'Dark', icon: Moon, description: 'Lower glare for evening sessions.' },
            ] as const
          ).map((option) => {
            const Icon = option.icon;
            const active = theme === option.value;
            return (
              <button
                key={option.value}
                type="button"
                onClick={() => setTheme(option.value)}
                aria-pressed={active}
                className={`flex items-start gap-3 rounded-xl border p-4 text-left transition-colors ${
                  active
                    ? 'border-primary bg-primary/5'
                    : 'border-border bg-card hover:bg-surface'
                }`}
              >
                <span
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${
                    active ? 'bg-primary text-primary-fg' : 'bg-surface text-muted'
                  }`}
                >
                  <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
                </span>
                <span>
                  <span className="block text-sm font-medium text-fg">{option.label}</span>
                  <span className="mt-0.5 block text-xs text-muted">{option.description}</span>
                </span>
              </button>
            );
          })}
        </div>
        <p className="mt-3 text-xs text-muted">
          Your choice is stored on this device and applied before the page loads.
        </p>
      </Card>

      <Card>
        <CardHeader
          title="Learning preferences"
          description="Language and learning style are part of your profile."
        />
        <dl className="grid gap-4 sm:grid-cols-2">
          <div>
            <dt className="text-xs font-medium uppercase tracking-wide text-muted">
              Explanation language
            </dt>
            <dd className="mt-1 text-sm text-fg">
              {labelFor(LANGUAGES, profile?.preferred_language ?? 'en')}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium uppercase tracking-wide text-muted">
              Learning style
            </dt>
            <dd className="mt-1 text-sm text-fg">
              {profile?.learning_style ? profile.learning_style.replace('_', ' & ') : 'Not set'}
            </dd>
          </div>
        </dl>
        <Link
          to="/profile"
          className="mt-4 inline-block text-sm font-medium text-primary hover:underline"
        >
          Edit learning preferences in your profile
        </Link>
      </Card>

      <Card>
        <CardHeader title="Account" description="Authentication is provided by Supabase Auth." />
        <div className="flex flex-col gap-3 rounded-xl border border-border bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-medium text-fg">{userEmail ?? 'Signed in'}</p>
            <p className="mt-0.5 text-xs text-muted">
              Sessions are managed by Supabase and refresh automatically.
            </p>
          </div>
          <Badge tone="success">Authenticated</Badge>
        </div>
        <div className="mt-4 flex justify-end">
          <Button
            variant="secondary"
            onClick={() => void signOut()}
            leftIcon={<LogOut className="h-4 w-4" aria-hidden="true" />}
          >
            Sign out
          </Button>
        </div>
      </Card>
    </div>
  );
}
