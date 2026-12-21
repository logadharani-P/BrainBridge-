-- BrainBridge Phase 1: Supabase schema hardening.
-- Run this in the Supabase SQL editor AFTER `alembic upgrade head` has created the
-- tables, or run it standalone if you prefer Supabase to own the schema.
--
-- It adds:
--   1. Row Level Security so a leaked anon key cannot read another student's rows.
--   2. A trigger that provisions a profile row for each new auth user.
--
-- The backend additionally scopes every query by the verified user id and is the
-- only writer for profile/interest data. RLS here is defence in depth: an
-- authenticated owner can only SELECT their own rows, and direct client writes
-- are denied. The new-user trigger runs as a security-definer function owned by
-- the schema owner, so it still provisions profiles without a client INSERT policy.

-- ---------------------------------------------------------------------------
-- 1. Row Level Security
-- ---------------------------------------------------------------------------

alter table public.profiles enable row level security;
alter table public.student_interests enable row level security;

-- Remove older owner-write policies from previously applied versions.
drop policy if exists "profiles_insert_own" on public.profiles;
drop policy if exists "profiles_update_own" on public.profiles;
drop policy if exists "student_interests_all_own" on public.student_interests;
drop policy if exists "interests_all_own" on public.student_interests;

drop policy if exists "profiles_select_own" on public.profiles;
create policy "profiles_select_own"
    on public.profiles for select
    to authenticated
    using (auth.uid() = user_id);

drop policy if exists "student_interests_select_own" on public.student_interests;
create policy "student_interests_select_own"
    on public.student_interests for select
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = student_interests.profile_id
              and p.user_id = auth.uid()
        )
    );

-- ---------------------------------------------------------------------------
-- 2. Provision a profile for every new auth user
-- ---------------------------------------------------------------------------

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
    insert into public.profiles (id, user_id, email, preferred_language)
    values (gen_random_uuid()::text, new.id::text, new.email, 'en')
    on conflict (user_id) do nothing;
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_user();

-- ---------------------------------------------------------------------------
-- 3. Enable pgvector for Phase 2 RAG (safe to run now)
-- ---------------------------------------------------------------------------

create extension if not exists vector;
