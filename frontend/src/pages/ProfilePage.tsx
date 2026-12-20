import { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useQueryClient } from '@tanstack/react-query';
import { Check, Save } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { ErrorState } from '@/components/common/ErrorState';
import { Input } from '@/components/common/Input';
import { Select } from '@/components/common/Select';
import { PageLoader } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { profileQueryKey, useProfile } from '@/hooks/useProfile';
import { api } from '@/services/api';
import type { InterestCategory, Profile } from '@/types/api';
import { ACADEMIC_LEVELS, INTEREST_CATEGORIES, LANGUAGES, LEARNING_STYLES } from '@/utils/options';
import { profileDetailsSchema, type ProfileDetailsValues } from '@/utils/validation';

const YEAR_OPTIONS = [1, 2, 3, 4, 5, 6].map((year) => ({ value: year, label: `Year ${year}` }));
const SEMESTER_OPTIONS = Array.from({ length: 12 }, (_, index) => ({
  value: index + 1,
  label: `Semester ${index + 1}`,
}));

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

function DetailsForm({ profile }: { profile: Profile }) {
  const { session, userId } = useAuth();
  const queryClient = useQueryClient();
  const toast = useToast();

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<ProfileDetailsValues>({
    resolver: zodResolver(profileDetailsSchema),
    defaultValues: {
      full_name: profile.full_name ?? '',
      academic_level: profile.academic_level ?? ('' as ProfileDetailsValues['academic_level']),
      programme: profile.programme ?? '',
      current_year: profile.current_year ?? 1,
      current_semester: profile.current_semester ?? 1,
      preferred_language: profile.preferred_language,
      learning_style: profile.learning_style ?? ('' as ProfileDetailsValues['learning_style']),
    },
  });

  useEffect(() => {
    reset({
      full_name: profile.full_name ?? '',
      academic_level: profile.academic_level ?? ('' as ProfileDetailsValues['academic_level']),
      programme: profile.programme ?? '',
      current_year: profile.current_year ?? 1,
      current_semester: profile.current_semester ?? 1,
      preferred_language: profile.preferred_language,
      learning_style: profile.learning_style ?? ('' as ProfileDetailsValues['learning_style']),
    });
  }, [profile, reset]);

  const onSubmit = handleSubmit(async (values) => {
    if (!session) return;
    try {
      const updated = await api.updateProfile(session.access_token, values);
      queryClient.setQueryData(profileQueryKey(userId), updated);
      await queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      toast.success('Profile updated', 'Your details have been saved.');
    } catch (error) {
      toast.error(
        'Could not save your profile',
        error instanceof Error ? error.message : 'Please try again.',
      );
    }
  });

  return (
    <Card>
      <CardHeader title="Personal details" description="Used to tailor explanations and resources." />
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Input
            label="Full name"
            error={errors.full_name?.message}
            {...register('full_name')}
          />
          <Input
            label="Email address"
            value={profile.email ?? ''}
            readOnly
            disabled
            id="profile-email"
            className="cursor-not-allowed bg-surface text-muted"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Select
            label="Academic level"
            placeholder="Select your level"
            options={ACADEMIC_LEVELS}
            error={errors.academic_level?.message}
            {...register('academic_level')}
          />
          <Input
            label="Degree / programme"
            error={errors.programme?.message}
            {...register('programme')}
          />
        </div>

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

        <div className="grid gap-4 sm:grid-cols-2">
          <Select
            label="Preferred learning style"
            placeholder="Select a learning style"
            options={LEARNING_STYLES}
            error={errors.learning_style?.message}
            {...register('learning_style')}
          />
          <Select
            label="Preferred language"
            options={LANGUAGES}
            error={errors.preferred_language?.message}
            {...register('preferred_language')}
          />
        </div>

        <div className="flex justify-end border-t border-border pt-4">
          <Button
            type="submit"
            loading={isSubmitting}
            disabled={!isDirty}
            leftIcon={<Save className="h-4 w-4" aria-hidden="true" />}
          >
            Save changes
          </Button>
        </div>
      </form>
    </Card>
  );
}

function InterestsForm({ profile }: { profile: Profile }) {
  const { session, userId } = useAuth();
  const queryClient = useQueryClient();
  const toast = useToast();

  const initial = profile.interests.map((interest) => interest.category);
  const [selected, setSelected] = useState<InterestCategory[]>(initial);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setSelected(profile.interests.map((interest) => interest.category));
  }, [profile]);

  const toggle = (category: InterestCategory) => {
    setSelected((current) =>
      current.includes(category)
        ? current.filter((item) => item !== category)
        : [...current, category],
    );
  };

  const dirty =
    selected.length !== initial.length ||
    selected.some((category) => !initial.includes(category));

  const save = async () => {
    if (!session) return;
    if (selected.length === 0) {
      toast.error('Choose at least one interest', 'Select one or more categories before saving.');
      return;
    }
    setSaving(true);
    try {
      const updated = await api.replaceInterests(session.access_token, selected);
      queryClient.setQueryData(profileQueryKey(userId), updated);
      await queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      toast.success('Interests updated', 'Your recommendations will use these interests.');
    } catch (error) {
      toast.error(
        'Could not save interests',
        error instanceof Error ? error.message : 'Please try again.',
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card>
      <CardHeader
        title="Learning interests"
        description="Topics you want to explore or strengthen."
      />
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2" role="group" aria-label="Learning interests">
        {INTEREST_CATEGORIES.map((category) => {
          const active = selected.includes(category);
          return (
            <button
              key={category}
              type="button"
              role="checkbox"
              aria-checked={active}
              onClick={() => toggle(category)}
              className={`flex items-center justify-between gap-2 rounded-xl border px-4 py-3 text-left text-sm font-medium transition-colors ${
                active
                  ? 'border-primary bg-primary/10 text-primary'
                  : 'border-border bg-card text-fg hover:bg-surface'
              }`}
            >
              {category}
              <span
                className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${
                  active ? 'border-primary bg-primary text-primary-fg' : 'border-border'
                }`}
                aria-hidden="true"
              >
                {active && <Check className="h-3.5 w-3.5" />}
              </span>
            </button>
          );
        })}
      </div>
      <div className="mt-4 flex justify-end border-t border-border pt-4">
        <Button onClick={() => void save()} loading={saving} disabled={!dirty}>
          Save interests
        </Button>
      </div>
    </Card>
  );
}

export function ProfilePage() {
  const { userEmail } = useAuth();
  const { data: profile, isLoading, isError, error, refetch } = useProfile();

  if (isLoading) return <PageLoader label="Loading your profile…" />;

  if (isError || !profile) {
    return (
      <ErrorState
        title="We couldn't load your profile"
        message={
          error instanceof Error
            ? error.message
            : 'The BrainBridge API did not respond. Check that the backend is running.'
        }
        onRetry={() => void refetch()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-fg">Profile</h1>
        <p className="mt-1 text-sm text-muted">
          Manage the academic details BrainBridge uses to personalise your learning.
        </p>
      </div>

      <Card>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-medium text-fg">{profile.full_name ?? 'Student'}</p>
            <p className="text-sm text-muted">{userEmail ?? profile.email ?? '—'}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={profile.onboarding_completed ? 'success' : 'warning'}>
              {profile.onboarding_completed ? 'Onboarding complete' : 'Onboarding incomplete'}
            </Badge>
            <Badge tone="neutral">Member since {formatDate(profile.created_at)}</Badge>
          </div>
        </div>
      </Card>

      <DetailsForm profile={profile} />
      <InterestsForm profile={profile} />
    </div>
  );
}
