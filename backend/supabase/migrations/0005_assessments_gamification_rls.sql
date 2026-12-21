-- BrainBridge Phase 4 + 5: Row Level Security for assessments, attempts,
-- XP ledger, achievements, verified learning activity and study plans.
-- Run this in the Supabase SQL editor AFTER `alembic upgrade head`.
--
-- Every table is scoped through profiles.user_id = auth.uid(). Direct client
-- writes to XP, badges, activities and attempt totals are deliberately denied:
-- policies below only allow owners to read their own rows (and write rows that
-- are strictly owner-scoped where the API uses a user session). Grading,
-- rewards and verified completions are produced only by the backend service.

alter table public.assessments enable row level security;
alter table public.assessment_questions enable row level security;
alter table public.assessment_attempts enable row level security;
alter table public.attempt_answers enable row level security;
alter table public.achievement_definitions enable row level security;
alter table public.student_achievements enable row level security;
alter table public.xp_transactions enable row level security;
alter table public.learning_activities enable row level security;
alter table public.study_plans enable row level security;
alter table public.study_plan_items enable row level security;

-- ---------------------------------------------------------------------------
-- Assessments and questions: owner can read/manage via their profile.
-- ---------------------------------------------------------------------------
drop policy if exists "assessments_all_own" on public.assessments;
create policy "assessments_all_own"
    on public.assessments for all
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = assessments.profile_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.profiles p
            where p.id = assessments.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "assessment_questions_select_own" on public.assessment_questions;
create policy "assessment_questions_select_own"
    on public.assessment_questions for select
    to authenticated
    using (
        exists (
            select 1
            from public.assessments a
            join public.profiles p on p.id = a.profile_id
            where a.id = assessment_questions.assessment_id
              and p.user_id = auth.uid()
        )
    );

-- ---------------------------------------------------------------------------
-- Attempts and answers: read-only for the owner. Server-side grading only.
-- ---------------------------------------------------------------------------
drop policy if exists "assessment_attempts_select_own" on public.assessment_attempts;
create policy "assessment_attempts_select_own"
    on public.assessment_attempts for select
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = assessment_attempts.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "attempt_answers_select_own" on public.attempt_answers;
create policy "attempt_answers_select_own"
    on public.attempt_answers for select
    to authenticated
    using (
        exists (
            select 1
            from public.assessment_attempts aa
            join public.profiles p on p.id = aa.profile_id
            where aa.id = attempt_answers.attempt_id
              and p.user_id = auth.uid()
        )
    );

-- ---------------------------------------------------------------------------
-- Achievement catalogue: readable by any authenticated student.
-- Unlocks: read-only for the owner (awarded only by the server).
-- ---------------------------------------------------------------------------
drop policy if exists "achievement_definitions_select_authenticated"
    on public.achievement_definitions;
create policy "achievement_definitions_select_authenticated"
    on public.achievement_definitions for select
    to authenticated
    using (true);

drop policy if exists "student_achievements_select_own" on public.student_achievements;
create policy "student_achievements_select_own"
    on public.student_achievements for select
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = student_achievements.profile_id
              and p.user_id = auth.uid()
        )
    );

-- ---------------------------------------------------------------------------
-- XP ledger, verified activity and study plans: owner read-only / owner
-- scoped writes where needed (plan items only through backend verification).
-- ---------------------------------------------------------------------------
drop policy if exists "xp_transactions_select_own" on public.xp_transactions;
create policy "xp_transactions_select_own"
    on public.xp_transactions for select
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = xp_transactions.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "learning_activities_select_own" on public.learning_activities;
create policy "learning_activities_select_own"
    on public.learning_activities for select
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = learning_activities.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "study_plans_all_own" on public.study_plans;
create policy "study_plans_all_own"
    on public.study_plans for all
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = study_plans.profile_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.profiles p
            where p.id = study_plans.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "study_plan_items_all_own" on public.study_plan_items;
create policy "study_plan_items_all_own"
    on public.study_plan_items for all
    to authenticated
    using (
        exists (
            select 1
            from public.study_plans sp
            join public.profiles p on p.id = sp.profile_id
            where sp.id = study_plan_items.plan_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1
            from public.study_plans sp
            join public.profiles p on p.id = sp.profile_id
            where sp.id = study_plan_items.plan_id
              and p.user_id = auth.uid()
        )
    );
