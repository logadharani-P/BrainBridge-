import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useQueryClient } from '@tanstack/react-query';
import { AlertCircle, ArrowLeft, ArrowRight, Check, LogOut } from 'lucide-react';

import { Button } from '@/components/common/Button';
import { Card } from '@/components/common/Card';
import { Input } from '@/components/common/Input';
import { Select } from '@/components/common/Select';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { profileQueryKey, useProfile } from '@/hooks/useProfile';
import { api } from '@/services/api';
import type { InterestCategory } from '@/types/api';
import {
  ACADEMIC_LEVELS,
  INTEREST_CATEGORIES,
  LANGUAGES,
  LEARNING_STYLES,
} from '@/utils/options';
import { onboardingSchema, type OnboardingValues } from '@/utils/validation';

const STEPS = [
  { title: 'Academic details', fields: ['full_name', 'academic_level', 'programme', 'current_year', 'current_semester'] as const },
  { title: 'Learning preferences', fields: ['learning_style', 'preferred_language'] as const },
  { title: 'Your interests', fields: ['interests'] as const },
];

const YEAR_OPTIONS = [1, 2, 3, 4, 5, 6].map((year) => ({ value: year, label: `Year ${year}` }));
const SEMESTER_OPTIONS = Array.from({ length: 12 }, (_, index) => ({
  value: index + 1,
  label: `Semester ${index + 1}`,
}));

export function OnboardingPage() {
  const { session, userId, signOut } = useAuth();
  const { data: existingProfile } = useProfile();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();

  const [step, setStep] = useState(0);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    trigger,
    watch,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<OnboardingValues>({
    resolver: zodResolver(onboardingSchema),
    mode: 'onTouched',
    defaultValues: {
      full_name: existingProfile?.full_name ?? '',
      academic_level: existingProfile?.academic_level ?? ('' as OnboardingValues['academic_level']),
      programme: existingProfile?.programme ?? '',
      current_year: existingProfile?.current_year ?? 1,
      current_semester: existingProfile?.current_semester ?? 1,
      preferred_language: existingProfile?.preferred_language ?? 'en',
      learning_style: existingProfile?.learning_style ?? ('' as OnboardingValues['learning_style']),
      interests: existingProfile?.interests.map((interest) => interest.category) ?? [],
    },
  });

  const selectedInterests = watch('interests');

  const toggleInterest = (category: InterestCategory) => {
    const next = selectedInterests.includes(category)
      ? selectedInterests.filter((item) => item !== category)
      : [...selectedInterests, category];
    setValue('interests', next, { shouldValidate: false });
  };

  const goNext = async () => {
    const valid = await trigger([...STEPS[step].fields]);
    if (valid) setStep((current) => Math.min(current + 1, STEPS.length - 1));
  };

  const goBack = () => setStep((current) => Math.max(current - 1, 0));

  const onSubmit = handleSubmit(async (values) => {
    if (!session) return;
    setSubmitError(null);
    try {
      const updated = await api.submitOnboarding(session.access_token, values);
      queryClient.setQueryData(profileQueryKey(userId), updated);
      await queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      toast.success('Profile ready', 'Your onboarding details have been saved.');
      navigate('/', { replace: true });
    } catch (error) {
      setSubmitError(
        error instanceof Error
          ? error.message
          : 'Could not save your onboarding details. Please try again.',
      );
    }
  });

  const progress = Math.round(((step + 1) / STEPS.length) * 100);

  return (
    <div className="min-h-screen bg-bg">
      <header className="flex items-center justify-between border-b border-border bg-card px-4 py-4 sm:px-8">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-sm font-bold text-primary-fg">
            B
          </span>
          <span className="text-base font-semibold tracking-tight text-fg">BrainBridge</span>
        </div>
        <button
          type="button"
          onClick={() => void signOut()}
          className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-muted transition-colors hover:bg-surface hover:text-fg"
        >
          <LogOut className="h-4 w-4" aria-hidden="true" />
          Sign out
        </button>
      </header>

      <main className="mx-auto w-full max-w-2xl px-4 py-8 sm:px-6 sm:py-12">
        <div className="mb-6">
          <p className="text-sm font-medium text-primary">Set up your learning profile</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-fg">
            Tell BrainBridge about your studies
          </h1>
          <p className="mt-1.5 text-sm text-muted">
            This shapes how explanations are pitched and which resources are recommended. You
            can change it later in your profile.
          </p>
        </div>

        <div className="mb-4">
          <div className="mb-1.5 flex items-center justify-between text-xs font-medium text-muted">
            <span>
              Step {step + 1} of {STEPS.length}: {STEPS[step].title}
            </span>
            <span>{progress}%</span>
          </div>
          <div
            className="h-1.5 overflow-hidden rounded-full bg-surface"
            role="progressbar"
            aria-valuenow={step + 1}
            aria-valuemin={1}
            aria-valuemax={STEPS.length}
            aria-label="Onboarding progress"
          >
            <div
              className="h-full rounded-full bg-primary transition-[width] duration-300"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>

        <Card>
          <form onSubmit={onSubmit} noValidate>
            {step === 0 && (
              <div className="space-y-4">
                <Input
                  label="Full name"
                  autoComplete="name"
                  placeholder="e.g. Meera Raman"
                  error={errors.full_name?.message}
                  {...register('full_name')}
                />

                <Select
                  label="Academic level"
                  placeholder="Select your level"
                  options={ACADEMIC_LEVELS}
                  error={errors.academic_level?.message}
                  {...register('academic_level')}
                />

                <Input
                  label="Degree / programme"
                  placeholder="e.g. B.E. Computer Science and Engineering"
                  error={errors.programme?.message}
                  {...register('programme')}
                />

                <div className="grid gap-4 sm:grid-cols-2">
                  <Select
                    label="Current year"
                    options={YEAR_OPTIONS}
                    error={errors.current_year?.message}
                    {...register('current_year', { setValueAs: (value) => Number(value) })}
                  />
                  <Select
                    label="Current semester"
                    options={SEMESTER_OPTIONS}
                    error={errors.current_semester?.message}
                    {...register('current_semester', { setValueAs: (value) => Number(value) })}
                  />
                </div>
              </div>
            )}

            {step === 1 && (
              <div className="space-y-4">
                <Select
                  label="Preferred learning style"
                  placeholder="Select a learning style"
                  options={LEARNING_STYLES}
                  error={errors.learning_style?.message}
                  {...register('learning_style')}
                />

                <fieldset>
                  <legend className="label-base">Preferred explanation language</legend>
                  <div className="grid gap-3 sm:grid-cols-2">
                    {LANGUAGES.map((language) => (
                      <label
                        key={language.value}
                        className="flex cursor-pointer items-center gap-3 rounded-xl border border-border bg-card p-3.5 text-sm font-medium text-fg has-[:checked]:border-primary has-[:checked]:bg-primary/5"
                      >
                        <input
                          type="radio"
                          value={language.value}
                          className="h-4 w-4 accent-[rgb(var(--bb-primary))]"
                          {...register('preferred_language')}
                        />
                        {language.label}
                      </label>
                    ))}
                  </div>
                  {errors.preferred_language?.message && (
                    <p className="mt-1.5 text-sm text-error" role="alert">
                      {errors.preferred_language.message}
                    </p>
                  )}
                  <p className="mt-2 text-xs text-muted">
                    The AI assistant and generated explanations will default to this language.
                  </p>
                </fieldset>
              </div>
            )}

            {step === 2 && (
              <div>
                <p className="text-sm text-muted">
                  Choose at least one area you want to learn or improve in.
                </p>
                <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-2" role="group" aria-label="Learning interests">
                  {INTEREST_CATEGORIES.map((category) => {
                    const selected = selectedInterests.includes(category);
                    return (
                      <button
                        key={category}
                        type="button"
                        role="checkbox"
                        aria-checked={selected}
                        onClick={() => toggleInterest(category)}
                        className={`flex items-center justify-between gap-2 rounded-xl border px-4 py-3 text-left text-sm font-medium transition-colors ${
                          selected
                            ? 'border-primary bg-primary/10 text-primary'
                            : 'border-border bg-card text-fg hover:bg-surface'
                        }`}
                      >
                        {category}
                        <span
                          className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${
                            selected ? 'border-primary bg-primary text-primary-fg' : 'border-border'
                          }`}
                          aria-hidden="true"
                        >
                          {selected && <Check className="h-3.5 w-3.5" />}
                        </span>
                      </button>
                    );
                  })}
                </div>
                {errors.interests?.message && (
                  <p className="mt-2 text-sm text-error" role="alert">
                    {errors.interests.message}
                  </p>
                )}
              </div>
            )}

            {submitError && (
              <div
                role="alert"
                className="mt-4 flex items-start gap-2.5 rounded-xl border border-error/30 bg-error/5 p-3 text-sm text-fg"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-error" aria-hidden="true" />
                <span>{submitError}</span>
              </div>
            )}

            <div className="mt-6 flex items-center justify-between gap-3 border-t border-border pt-5">
              <Button
                type="button"
                variant="secondary"
                onClick={goBack}
                disabled={step === 0 || isSubmitting}
                leftIcon={<ArrowLeft className="h-4 w-4" aria-hidden="true" />}
              >
                Back
              </Button>

              {step < STEPS.length - 1 ? (
                <Button
                  type="button"
                  onClick={() => void goNext()}
                  leftIcon={<ArrowRight className="h-4 w-4" aria-hidden="true" />}
                >
                  Continue
                </Button>
              ) : (
                <Button type="submit" loading={isSubmitting}>
                  {isSubmitting ? 'Saving…' : 'Finish setup'}
                </Button>
              )}
            </div>
          </form>
        </Card>
      </main>
    </div>
  );
}
