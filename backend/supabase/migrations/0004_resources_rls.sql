-- BrainBridge Phase 3.1: Row Level Security for saved educational resources
-- and resource interaction history.
-- Run this in the Supabase SQL editor AFTER `alembic upgrade head`.
--
-- The backend scopes every query through the verified user id (profiles.user_id
-- = auth.uid()). RLS here is defence in depth so the anon/authenticated keys
-- cannot read or change another student's saved resources or history.

alter table public.saved_books enable row level security;
alter table public.saved_videos enable row level security;
alter table public.resource_history enable row level security;

drop policy if exists "saved_books_all_own" on public.saved_books;
create policy "saved_books_all_own"
    on public.saved_books for all
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = saved_books.profile_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.profiles p
            where p.id = saved_books.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "saved_videos_all_own" on public.saved_videos;
create policy "saved_videos_all_own"
    on public.saved_videos for all
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = saved_videos.profile_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.profiles p
            where p.id = saved_videos.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "resource_history_all_own" on public.resource_history;
create policy "resource_history_all_own"
    on public.resource_history for all
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = resource_history.profile_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.profiles p
            where p.id = resource_history.profile_id
              and p.user_id = auth.uid()
        )
    );
