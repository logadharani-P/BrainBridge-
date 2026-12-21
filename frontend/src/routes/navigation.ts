import {
  Bookmark,
  ClipboardCheck,
  FileText,
  History,
  Home,
  Library,
  ListChecks,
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
  { to: '/books', label: 'Discover Books', icon: Library },
  { to: '/videos', label: 'Learn Through Videos', icon: PlayCircle },
  { to: '/saved', label: 'Saved Library', icon: Bookmark },
  { to: '/history', label: 'Resource History', icon: History },
  { to: '/assessments', label: 'Weekly Assessments', icon: ClipboardCheck },
  { to: '/gamification', label: 'Gamified Learning', icon: Trophy },
  { to: '/study-plan', label: 'Study Plan', icon: ListChecks },
  { to: '/progress', label: 'My Progress', icon: TrendingUp },
  { to: '/profile', label: 'Profile', icon: User },
  { to: '/settings', label: 'Settings', icon: Settings },
];
