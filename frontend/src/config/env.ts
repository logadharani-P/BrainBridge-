/**
 * Public runtime configuration. Only VITE_-prefixed variables are exposed to the
 * browser by Vite, and only public values belong in them.
 */
const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL ?? '').trim();
const supabaseAnonKey = (import.meta.env.VITE_SUPABASE_ANON_KEY ?? '').trim();

export const env = {
  supabaseUrl,
  supabaseAnonKey,
  apiBaseUrl: (
    import.meta.env.VITE_API_BASE_URL?.trim() || 'http://localhost:8000/api/v1'
  ).replace(/\/+$/, ''),
} as const;

export const isSupabaseConfigured = Boolean(env.supabaseUrl && env.supabaseAnonKey);
