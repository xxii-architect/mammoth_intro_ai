import { createClient } from '@supabase/supabase-js'
import { resolveSupabasePublicKey } from './supabaseConfig'

const url     = import.meta.env.VITE_SUPABASE_URL      || ''
const publicKey = resolveSupabasePublicKey(
  import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || '',
  import.meta.env.VITE_SUPABASE_ANON_KEY || '',
)

export const supabaseConfigured = Boolean(url && publicKey)
export const supabase = createClient(url, publicKey, {
  auth: {
    persistSession:     true,
    autoRefreshToken:   true,
    detectSessionInUrl: true,
  },
})

export async function getSession() {
  const { data } = await supabase.auth.getSession()
  return data?.session ?? null
}

export async function getAccessToken() {
  const session = await getSession()
  return session?.access_token ?? null
}

export async function signInWithEmail(email, password) {
  return supabase.auth.signInWithPassword({ email, password })
}

export async function signUpWithEmail(email, password, options = {}) {
  return supabase.auth.signUp({
    email,
    password,
    options,
  })
}

// Per-user caches that must not leak to the next account on a shared browser.
const USER_SCOPED_CACHE_KEYS = [
  'mammoth_chat_task_cards_v1',
  'mammoth_artifact_library_v1',
  'mammoth_agent_threads_v1',
]

export async function signOut() {
  const result = await supabase.auth.signOut()
  if (result.error) return result
  try {
    USER_SCOPED_CACHE_KEYS.forEach((key) => localStorage.removeItem(key))
    Object.keys(localStorage).filter(key => key.startsWith('mammoth_education_threads_v1:'))
      .forEach(key => localStorage.removeItem(key))
  } catch {
    // Storage may be unavailable (private mode); sign-out must still proceed.
  }
  return result
}
