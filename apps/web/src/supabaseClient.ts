import { createClient } from "@supabase/supabase-js";

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL as string | undefined) || "";
const supabasePublishableKey =
  (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string | undefined) || "";

export const isSupabaseClientConfigured = Boolean(supabaseUrl && supabasePublishableKey);

export const supabase = isSupabaseClientConfigured
  ? createClient(supabaseUrl, supabasePublishableKey)
  : null;
