-- BrainBridge Phase 2.3: Row Level Security for study documents and generated
-- study material, plus private Storage policies for uploaded files.
-- Run this in the Supabase SQL editor AFTER `alembic upgrade head`.
--
-- The backend scopes every query through the verified user id and uses the
-- service-role key server-side only. RLS here is defence in depth so the
-- anon/authenticated Supabase keys cannot read or change another student's
-- documents, chunks, summaries, flashcards, practice questions or files.

-- Ensure pgvector exists (the migration also does this on PostgreSQL).
create extension if not exists vector;

alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;
alter table public.document_summaries enable row level security;
alter table public.flashcards enable row level security;
alter table public.practice_questions enable row level security;

drop policy if exists "documents_all_own" on public.documents;
create policy "documents_all_own"
    on public.documents for all
    to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = documents.profile_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.profiles p
            where p.id = documents.profile_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "document_chunks_all_own" on public.document_chunks;
create policy "document_chunks_all_own"
    on public.document_chunks for all
    to authenticated
    using (
        exists (
            select 1
            from public.documents d
            join public.profiles p on p.id = d.profile_id
            where d.id = document_chunks.document_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1
            from public.documents d
            join public.profiles p on p.id = d.profile_id
            where d.id = document_chunks.document_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "document_summaries_all_own" on public.document_summaries;
create policy "document_summaries_all_own"
    on public.document_summaries for all
    to authenticated
    using (
        exists (
            select 1
            from public.documents d
            join public.profiles p on p.id = d.profile_id
            where d.id = document_summaries.document_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1
            from public.documents d
            join public.profiles p on p.id = d.profile_id
            where d.id = document_summaries.document_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "flashcards_all_own" on public.flashcards;
create policy "flashcards_all_own"
    on public.flashcards for all
    to authenticated
    using (
        exists (
            select 1
            from public.documents d
            join public.profiles p on p.id = d.profile_id
            where d.id = flashcards.document_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1
            from public.documents d
            join public.profiles p on p.id = d.profile_id
            where d.id = flashcards.document_id
              and p.user_id = auth.uid()
        )
    );

drop policy if exists "practice_questions_all_own" on public.practice_questions;
create policy "practice_questions_all_own"
    on public.practice_questions for all
    to authenticated
    using (
        exists (
            select 1
            from public.documents d
            join public.profiles p on p.id = d.profile_id
            where d.id = practice_questions.document_id
              and p.user_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1
            from public.documents d
            join public.profiles p on p.id = d.profile_id
            where d.id = practice_questions.document_id
              and p.user_id = auth.uid()
        )
    );

-- ---------------------------------------------------------------------------
-- Private Storage bucket for uploaded study documents.
-- ---------------------------------------------------------------------------
-- 1. Create a PRIVATE bucket named `study-materials` (or the value of
--    SUPABASE_STORAGE_BUCKET) in Supabase Dashboard > Storage.
-- 2. Objects are stored under `<auth.uid()>/<document_id>.<ext>`. The backend
--    accesses Storage with the server-only service-role key, which bypasses
--    these policies; they restrict direct client access via the anon key.
-- 3. Frontend clients never receive storage paths or signed URLs.

insert into storage.buckets (id, name, public)
values ('study-materials', 'study-materials', false)
on conflict (id) do update set public = false;

drop policy if exists "study_materials_objects_select_own" on storage.objects;
create policy "study_materials_objects_select_own"
    on storage.objects for select
    to authenticated
    using (
        bucket_id = 'study-materials'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

drop policy if exists "study_materials_objects_insert_own" on storage.objects;
create policy "study_materials_objects_insert_own"
    on storage.objects for insert
    to authenticated
    with check (
        bucket_id = 'study-materials'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

drop policy if exists "study_materials_objects_delete_own" on storage.objects;
create policy "study_materials_objects_delete_own"
    on storage.objects for delete
    to authenticated
    using (
        bucket_id = 'study-materials'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

-- Optional: add an approximate-nearest-neighbour index after you have data
-- and only when EMBEDDING_DIMENSION <= 2000 (pgvector HNSW limit):
--   create index ix_document_chunks_embedding_hnsw
--       on public.document_chunks
--       using hnsw (embedding vector_cosine_ops);
