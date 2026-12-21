import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';

import { ErrorState } from '@/components/common/ErrorState';
import { PageLoader } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useProfile } from '@/hooks/useProfile';
import { AppLayout } from '@/layouts/AppLayout';
import { AssessmentResultsPage } from '@/pages/AssessmentResultsPage';
import { AssessmentsPage } from '@/pages/AssessmentsPage';
import { AssessmentTakePage } from '@/pages/AssessmentTakePage';
import { AssistantPage } from '@/pages/AssistantPage';
import { BooksPage } from '@/pages/BooksPage';
import { ConfigurationRequiredPage } from '@/pages/ConfigurationRequiredPage';
import { DashboardPage } from '@/pages/DashboardPage';
import { ForgotPasswordPage } from '@/pages/ForgotPasswordPage';
import { GamificationPage } from '@/pages/GamificationPage';
import { HistoryPage } from '@/pages/HistoryPage';
import { LoginPage } from '@/pages/LoginPage';
import { NotFoundPage } from '@/pages/NotFoundPage';
import { OnboardingPage } from '@/pages/OnboardingPage';
import { ProfilePage } from '@/pages/ProfilePage';
import { ProgressPage } from '@/pages/ProgressPage';
import { RegisterPage } from '@/pages/RegisterPage';
import { ResetPasswordPage } from '@/pages/ResetPasswordPage';
import { SavedResourcesPage } from '@/pages/SavedResourcesPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { StudyMaterialsPage } from '@/pages/StudyMaterialsPage';
import { StudyPlanPage } from '@/pages/StudyPlanPage';
import { VideosPage } from '@/pages/VideosPage';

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
