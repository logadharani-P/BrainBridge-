import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import {
  ClipboardCheck,
  Library,
  PlayCircle,
  Trophy,
} from 'lucide-react';

import { ErrorState } from '@/components/common/ErrorState';
import { PageLoader } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useProfile } from '@/hooks/useProfile';
import { AppLayout } from '@/layouts/AppLayout';
import { AssistantPage } from '@/pages/AssistantPage';
import { ConfigurationRequiredPage } from '@/pages/ConfigurationRequiredPage';
import { DashboardPage } from '@/pages/DashboardPage';
import { ForgotPasswordPage } from '@/pages/ForgotPasswordPage';
import { LoginPage } from '@/pages/LoginPage';
import { ModulePlannedPage } from '@/pages/ModulePlannedPage';
import { NotFoundPage } from '@/pages/NotFoundPage';
import { OnboardingPage } from '@/pages/OnboardingPage';
import { ProfilePage } from '@/pages/ProfilePage';
import { ProgressPage } from '@/pages/ProgressPage';
import { RegisterPage } from '@/pages/RegisterPage';
import { ResetPasswordPage } from '@/pages/ResetPasswordPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { StudyMaterialsPage } from '@/pages/StudyMaterialsPage';

function OnboardingGate() {
  const location = useLocation();
  const { data: profile, isLoading, isError, error, refetch } = useProfile();

  if (isLoading) return <PageLoader label="Loading your profile…" />;

  if (isError || !profile) {
    return (
      <div className="mx-auto flex min-h-screen max-w-xl items-center px-4">
        <div className="w-full">
          <ErrorState
            title="We couldn't load your profile"
            message={
              error instanceof Error
                ? error.message
                : 'The BrainBridge API did not respond. Make sure the backend is running and configured.'
            }
            onRetry={() => void refetch()}
          />
        </div>
      </div>
    );
  }

  const onOnboarding = location.pathname === '/onboarding';

  if (!profile.onboarding_completed && !onOnboarding) {
    return <Navigate to="/onboarding" replace />;
  }

  if (profile.onboarding_completed && onOnboarding) {
    return <Navigate to="/" replace />;
  }

  return <Outlet />;
}

function ProtectedRoute() {
  const { session } = useAuth();
  const location = useLocation();

  if (!session) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  return <OnboardingGate />;
}

function PublicOnly({ children }: { children: JSX.Element }) {
  const { session } = useAuth();
  if (session) return <Navigate to="/" replace />;
  return children;
}

export function AppRoutes() {
  const { configured, initializing } = useAuth();

  if (!configured) return <ConfigurationRequiredPage />;
  if (initializing) return <PageLoader label="Checking your session…" />;

  return (
    <Routes>
      <Route
        path="/login"
        element={
          <PublicOnly>
            <LoginPage />
          </PublicOnly>
        }
      />
      <Route
        path="/register"
        element={
          <PublicOnly>
            <RegisterPage />
          </PublicOnly>
        }
      />
      <Route
        path="/forgot-password"
        element={
          <PublicOnly>
            <ForgotPasswordPage />
          </PublicOnly>
        }
      />
      <Route path="/reset-password" element={<ResetPasswordPage />} />

      <Route element={<ProtectedRoute />}>
        <Route path="/onboarding" element={<OnboardingPage />} />

        <Route element={<AppLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/materials" element={<StudyMaterialsPage />} />
          <Route
            path="/books"
            element={
              <ModulePlannedPage
                title="Books & Resources"
                phase="Phase 3"
                icon={Library}
                summary="Discover real educational books by title, author, or subject."
                planned={[
                  'Book search through Google Books / Open Library, called from the backend',
                  'Covers, descriptions, author details, and legitimate reading links',
                  'Save favourites and track reading history per student',
                  'Subject and difficulty filters where reliable metadata exists',
                ]}
                requires={['GOOGLE_BOOKS_API_KEY (optional)', 'DATABASE_URL']}
              />
            }
          />
          <Route
            path="/videos"
            element={
              <ModulePlannedPage
                title="Video Library"
                phase="Phase 3"
                icon={PlayCircle}
                summary="Find educational videos from the official YouTube Data API."
                planned={[
                  'Topic and subject video search using the official YouTube Data API v3',
                  'Titles, channels, descriptions, thumbnails, and durations',
                  'Permitted embeds or external links — no scraping',
                  'Saved videos and watch history per student',
                ]}
                requires={['YOUTUBE_API_KEY', 'DATABASE_URL']}
              />
            }
          />
          <Route
            path="/assessments"
            element={
              <ModulePlannedPage
                title="Weekly Assessments"
                phase="Phase 4"
                icon={ClipboardCheck}
                summary="Take weekly quizzes and see topic-level feedback from real answers."
                planned={[
                  'Subject, topic, difficulty, and question-count selection',
                  'MCQs and short-answer questions generated with Gemini and schema-validated',
                  'One-question-at-a-time interface with progress and review',
                  'Scores, explanations, and topic-wise performance stored per attempt',
                ]}
                requires={['GEMINI_API_KEY', 'DATABASE_URL']}
              />
            }
          />
          <Route
            path="/gamification"
            element={
              <ModulePlannedPage
                title="Gamified Learning"
                phase="Phase 4"
                icon={Trophy}
                summary="Earn XP, streaks, and badges from real completed learning events."
                planned={[
                  'XP ledger validated server-side with duplicate-award protection',
                  'Daily streaks tracked from genuine activity days',
                  'Achievements unlocked only when their real conditions are met',
                  'Weekly learning goals and challenges',
                ]}
                requires={['DATABASE_URL']}
              />
            }
          />
          <Route path="/progress" element={<ProgressPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
