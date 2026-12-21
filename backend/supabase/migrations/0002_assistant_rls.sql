-- BrainBridge Phase 2.2: Row Level Security for assistant conversations and messages.
-- Run this in the Supabase SQL editor AFTER `alembic upgrade head`.
--
-- The backend scopes every query through the verified user id and is the only
-- writer for these tables (AI replies, titles and language changes go through
-- validated backend endpoints). RLS here is defence in depth so the
-- anon/authenticated keys cannot read or write another student's conversations,
-- nor inject arbitrary messages directly.
--
-- Authenticated owners can only SELECT their own rows. Direct client writes are
-- denied because every mutation is performed by the backend service.

alter table public.conversations enable row level security;
alter table public.messages enable row level security;

-- Remove older owner-write policies from previously applied versions.
drop policy if exists "conversations_all_own" on public.conversations;
drop policy if exists "messages_all_own" on public.messages;

drop policy if exists "conversations_select_own" on public.conversations;
create policy "conversations_select_own"
    on public.conversations for select
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = conversations.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "messages_select_own" on public.messages;
create policy "messages_select_own"
    on public.messages for select
    to authenticated
    using (
        exists (
            select 1
            from public.conversations c
            join public.profiles p on p.id = c.profile_id
            where c.id = messages.conversation_id
              and p.user_id = auth.uid()
        )
    );
