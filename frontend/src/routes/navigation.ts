import {
  ClipboardCheck,
  FileText,
  Home,
  Library,
  MessageSquareText,
  PlayCircle,
  Settings,
  TrendingUp,
  Trophy,
  User,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
  /** Phase in which this module is implemented; shown on planned pages. */
  phase?: string;
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/assistant', label: 'AI Assistant', icon: MessageSquareText },
  { to: '/materials', label: 'My Study Materials', icon: FileText },
  { to: '/books', label: 'Books & Resources', icon: Library, phase: 'Phase 3' },
  { to: '/videos', label: 'Video Library', icon: PlayCircle, phase: 'Phase 3' },
  { to: '/assessments', label: 'Weekly Assessments', icon: ClipboardCheck, phase: 'Phase 4' },
  { to: '/gamification', label: 'Gamified Learning', icon: Trophy, phase: 'Phase 4' },
  { to: '/progress', label: 'My Progress', icon: TrendingUp },
  { to: '/profile', label: 'Profile', icon: User },
  { to: '/settings', label: 'Settings', icon: Settings },
];
