import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { AlertCircle } from 'lucide-react';

import { Button } from '@/components/common/Button';
import { Input } from '@/components/common/Input';
import { Spinner } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { AuthLayout } from '@/layouts/AuthLayout';
import { resetPasswordSchema, type ResetPasswordValues } from '@/utils/validation';

export function ResetPasswordPage() {
  const { session, updatePassword, initializing } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [formError, setFormError] = useState<string | null>(null);
  const [linkUnusable, setLinkUnusable] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { password: '', confirmPassword: '' },
  });

  useEffect(() => {
    if (initializing) return;
    // Supabase parses the recovery token from the URL and creates a short-lived
    // session. Give it a moment before concluding the link is unusable.
    const timer = window.setTimeout(() => {
      if (!session) setLinkUnusable(true);
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [initializing, session]);

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await updatePassword(values.password);
      toast.success('Password updated', 'You can now use your new password to sign in.');
      navigate('/', { replace: true });
    } catch (error) {
      setFormError(
        error instanceof Error ? error.message : 'Could not update your password. Try again.',
      );
    }
  });

  if (!session) {
    return (
      <AuthLayout
        title="Choose a new password"
        subtitle="This page needs a valid password reset link."
      >
        {linkUnusable ? (
          <div className="rounded-xl border border-warning/30 bg-warning/5 p-4 text-sm text-fg">
            <p className="font-medium">This reset link is missing or has expired.</p>
            <p className="mt-1 text-muted">
              Request a new link from the forgot password page and open it in this browser.
            </p>
            <Button
              className="mt-4"
              variant="secondary"
              onClick={() => navigate('/forgot-password')}
            >
              Request a new link
            </Button>
          </div>
        ) : (
          <div className="flex items-center justify-center gap-2 py-6 text-sm text-muted">
            <Spinner /> Verifying your reset link…
          </div>
        )}
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Choose a new password"
      subtitle="Your reset link was verified. Set a new password for your account."
    >
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        {formError && (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-error/30 bg-error/5 p-3 text-sm text-fg"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-error" aria-hidden="true" />
            <span>{formError}</span>
          </div>
        )}

        <Input
          label="New password"
          type="password"
          autoComplete="new-password"
          placeholder="At least 8 characters"
          error={errors.password?.message}
          {...register('password')}
        />

        <Input
          label="Confirm new password"
          type="password"
          autoComplete="new-password"
          placeholder="Re-enter the new password"
          error={errors.confirmPassword?.message}
          {...register('confirmPassword')}
        />

        <Button type="submit" size="lg" fullWidth loading={isSubmitting}>
          {isSubmitting ? 'Updating password…' : 'Update password'}
        </Button>
      </form>
    </AuthLayout>
  );
}
