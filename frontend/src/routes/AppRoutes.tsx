import { Suspense, lazy } from 'react';
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';

import { ErrorState } from '@/components/common/ErrorState';
import { PageLoader } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useProfile } from '@/hooks/useProfile';
import { AppLayout } from '@/layouts/AppLayout';
import { ConfigurationRequiredPage } from '@/pages/ConfigurationRequiredPage';
import { ForgotPasswordPage } from '@/pages/ForgotPasswordPage';
import { LoginPage } from '@/pages/LoginPage';
import { NotFoundPage } from '@/pages/NotFoundPage';
import { RegisterPage } from '@/pages/RegisterPage';
import { ResetPasswordPage } from '@/pages/ResetPasswordPage';

// Protected pages are loaded on demand so the initial public/auth bundle stays
// small. Each named page export is mapped to a default export for React.lazy.
const OnboardingPage = lazy(() =>
  import('@/pages/OnboardingPage').then((module) => ({ default: module.OnboardingPage })),
);
const DashboardPage = lazy(() =>
  import('@/pages/DashboardPage').then((module) => ({ default: module.DashboardPage })),
);
const AssistantPage = lazy(() =>
  import('@/pages/AssistantPage').then((module) => ({ default: module.AssistantPage })),
);
const StudyMaterialsPage = lazy(() =>
  import('@/pages/StudyMaterialsPage').then((module) => ({
    default: module.StudyMaterialsPage,
  })),
);
const BooksPage = lazy(() =>
  import('@/pages/BooksPage').then((module) => ({ default: module.BooksPage })),
);
const VideosPage = lazy(() =>
  import('@/pages/VideosPage').then((module) => ({ default: module.VideosPage })),
);
const SavedResourcesPage = lazy(() =>
  import('@/pages/SavedResourcesPage').then((module) => ({
    default: module.SavedResourcesPage,
  })),
);
const HistoryPage = lazy(() =>
  import('@/pages/HistoryPage').then((module) => ({ default: module.HistoryPage })),
);
const AssessmentsPage = lazy(() =>
  import('@/pages/AssessmentsPage').then((module) => ({ default: module.AssessmentsPage })),
);
const AssessmentTakePage = lazy(() =>
  import('@/pages/AssessmentTakePage').then((module) => ({
    default: module.AssessmentTakePage,
  })),
);
const AssessmentResultsPage = lazy(() =>
  import('@/pages/AssessmentResultsPage').then((module) => ({
    default: module.AssessmentResultsPage,
  })),
);
const GamificationPage = lazy(() =>
  import('@/pages/GamificationPage').then((module) => ({
    default: module.GamificationPage,
  })),
);
const StudyPlanPage = lazy(() =>
  import('@/pages/StudyPlanPage').then((module) => ({ default: module.StudyPlanPage })),
);
const ProgressPage = lazy(() =>
  import('@/pages/ProgressPage').then((module) => ({ default: module.ProgressPage })),
);
const ProfilePage = lazy(() =>
  import('@/pages/ProfilePage').then((module) => ({ default: module.ProfilePage })),
);
const SettingsPage = lazy(() =>
  import('@/pages/SettingsPage').then((module) => ({ default: module.SettingsPage })),
);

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
        <Route
          path="/onboarding"
          element={
            <Suspense fallback={<PageLoader label="Loading…" />}>
              <OnboardingPage />
            </Suspense>
          }
        />

        <Route element={<AppLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/materials" element={<StudyMaterialsPage />} />
          <Route path="/books" element={<BooksPage />} />
          <Route path="/videos" element={<VideosPage />} />
          <Route path="/saved" element={<SavedResourcesPage />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/assessments" element={<AssessmentsPage />} />
          <Route path="/assessments/:assessmentId" element={<AssessmentTakePage />} />
          <Route
            path="/assessments/:assessmentId/results/:attemptId"
            element={<AssessmentResultsPage />}
          />
          <Route path="/gamification" element={<GamificationPage />} />
          <Route path="/study-plan" element={<StudyPlanPage />} />
          <Route path="/progress" element={<ProgressPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
