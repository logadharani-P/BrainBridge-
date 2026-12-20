-- BrainBridge Phase 2.2: Row Level Security for assistant conversations and messages.
-- Run this in the Supabase SQL editor AFTER `alembic upgrade head`.
--
-- The backend scopes every query through the verified user id, so RLS here is
-- defence in depth: even the anon/authenticated API keys cannot read or write
-- another student's conversations.

alter table public.conversations enable row level security;
alter table public.messages enable row level security;

drop policy if exists "conversations_all_own" on public.conversations;
create policy "conversations_all_own"
    on public.conversations for all
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = conversations.profile_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.profiles p
            where p.id = conversations.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "messages_all_own" on public.messages;
create policy "messages_all_own"
    on public.messages for all
    to authenticated
    using (
        exists (
            select 1
            from public.conversations c
            join public.profiles p on p.id = c.profile_id
            where c.id = messages.conversation_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1
            from public.conversations c
            join public.profiles p on p.id = c.profile_id
            where c.id = messages.conversation_id
              and p.user_id = auth.uid()
        )
    );
