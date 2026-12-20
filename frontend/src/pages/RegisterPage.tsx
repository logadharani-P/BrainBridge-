import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { AlertCircle, MailCheck } from 'lucide-react';

import { Button } from '@/components/common/Button';
import { Input } from '@/components/common/Input';
import { useAuth } from '@/context/AuthContext';
import { AuthLayout } from '@/layouts/AuthLayout';
import { registerSchema, type RegisterValues } from '@/utils/validation';

export function RegisterPage() {
  const { signUp } = useAuth();
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);
  const [confirmationSentTo, setConfirmationSentTo] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { fullName: '', email: '', password: '', confirmPassword: '' },
  });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      const result = await signUp(values.email, values.password, values.fullName);
      if (result.needsEmailConfirmation) {
        setConfirmationSentTo(values.email.trim());
        return;
      }
      navigate('/onboarding', { replace: true });
    } catch (error) {
      setFormError(
        error instanceof Error ? error.message : 'Registration failed. Please try again.',
      );
    }
  });

  if (confirmationSentTo) {
    return (
      <AuthLayout
        title="Check your inbox"
        subtitle="One more step to activate your account."
        footer={
          <Link to="/login" className="font-medium text-primary hover:underline">
            Back to sign in
          </Link>
        }
      >
        <div className="flex flex-col items-center rounded-xl border border-border bg-surface p-6 text-center">
          <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-success/10 text-success">
            <MailCheck className="h-5 w-5" aria-hidden="true" />
          </span>
          <p className="text-sm text-fg">
            We sent a confirmation link to{' '}
            <span className="font-semibold">{confirmationSentTo}</span>.
          </p>
          <p className="mt-2 text-sm text-muted">
            Open that link to verify your email, then sign in. Your account was created with
            Supabase Auth; no password is stored by BrainBridge.
          </p>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Create your account"
      subtitle="Start building your personal learning profile."
      footer={
        <>
          Already have an account?{' '}
          <Link to="/login" className="font-medium text-primary hover:underline">
            Sign in
          </Link>
        </>
      }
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
          label="Full name"
          autoComplete="name"
          placeholder="e.g. Meera Raman"
          error={errors.fullName?.message}
          {...register('fullName')}
        />

        <Input
          label="Email address"
          type="email"
          autoComplete="email"
          placeholder="you@example.edu"
          error={errors.email?.message}
          {...register('email')}
        />

        <Input
          label="Password"
          type="password"
          autoComplete="new-password"
          placeholder="At least 8 characters"
          hint="Use at least 8 characters."
          error={errors.password?.message}
          {...register('password')}
        />

        <Input
          label="Confirm password"
          type="password"
          autoComplete="new-password"
          placeholder="Re-enter your password"
          error={errors.confirmPassword?.message}
          {...register('confirmPassword')}
        />

        <Button type="submit" size="lg" fullWidth loading={isSubmitting}>
          {isSubmitting ? 'Creating account…' : 'Create account'}
        </Button>

        <p className="text-xs leading-relaxed text-muted">
          By creating an account you agree to use BrainBridge for your own learning. Your
          password is handled entirely by Supabase Auth and never reaches the BrainBridge
          backend.
        </p>
      </form>
    </AuthLayout>
  );
}
