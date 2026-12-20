import { Link, NavLink } from 'react-router-dom';
import { ChevronLeft, ChevronRight, LogOut } from 'lucide-react';

import { useAuth } from '@/context/AuthContext';
import { useTheme } from '@/context/ThemeContext';
import { NAV_ITEMS } from '@/routes/navigation';
import type { Profile } from '@/types/api';

interface SidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  profile?: Profile;
}

function initials(name: string | null | undefined, fallback: string): string {
  const source = (name ?? fallback).trim();
  if (!source) return 'S';
  const parts = source.split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function Sidebar({ collapsed, onToggleCollapse, profile }: SidebarProps) {
  const { signOut, userEmail } = useAuth();
  const { theme } = useTheme();

  return (
    <aside
      className={`hidden shrink-0 flex-col border-r border-border bg-card transition-[width] duration-200 lg:flex ${
        collapsed ? 'w-[72px]' : 'w-60'
      }`}
      aria-label="Primary navigation"
    >
      <div className="flex h-16 items-center gap-2.5 border-b border-border px-4">
        <Link
          to="/"
          className="flex min-w-0 items-center gap-2.5 rounded-lg"
          aria-label="BrainBridge home"
        >
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary text-sm font-bold text-primary-fg">
            B
          </span>
          {!collapsed && (
            <span className="truncate text-base font-semibold tracking-tight text-fg">
              BrainBridge
            </span>
          )}
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4">
        <ul className="space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  title={collapsed ? item.label : undefined}
                  className={({ isActive }) =>
                    [
                      'group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors',
                      collapsed ? 'justify-center' : '',
                      isActive
                        ? 'bg-primary/10 text-primary'
                        : 'text-muted hover:bg-surface hover:text-fg',
                    ].join(' ')
                  }
                >
                  <Icon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </NavLink>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="border-t border-border p-3">
        <div className={`mb-2 flex items-center gap-2.5 rounded-xl p-2 ${collapsed ? 'justify-center' : ''}`}>
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
            {initials(profile?.full_name, userEmail ?? 'Student')}
          </span>
          {!collapsed && (
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-fg">
                {profile?.full_name ?? 'Student'}
              </p>
              <p className="truncate text-xs text-muted">{userEmail ?? ''}</p>
            </div>
          )}
        </div>

        <div className={`flex items-center gap-1 ${collapsed ? 'flex-col' : 'justify-between'}`}>
          <button
            type="button"
            onClick={onToggleCollapse}
            className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-medium text-muted transition-colors hover:bg-surface hover:text-fg"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
          >
            {collapsed ? (
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            ) : (
              <>
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                Collapse
              </>
            )}
          </button>

          <button
            type="button"
            onClick={() => void signOut()}
            className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-medium text-muted transition-colors hover:bg-surface hover:text-fg"
            aria-label="Sign out"
            title="Sign out"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            {!collapsed && 'Sign out'}
          </button>
        </div>

        {!collapsed && (
          <p className="mt-2 px-2 text-[11px] text-muted/80">
            Theme: {theme === 'dark' ? 'Dark' : 'Light'}
          </p>
        )}
      </div>
    </aside>
  );
}
