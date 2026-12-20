import { createClient, type SupabaseClient } from '@supabase/supabase-js';

import { env, isSupabaseConfigured } from '@/config/env';

/**
 * Supabase is used for authentication (and, in later phases, private storage).
 * It is `null` when the project is not configured; the UI then shows a
 * configuration screen instead of pretending authentication works.
 */
export const supabase: SupabaseClient | null = isSupabaseConfigured
  ? createClient(env.supabaseUrl, env.supabaseAnonKey, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
        storageKey: 'brainbridge-auth',
      },
    })
  : null;
