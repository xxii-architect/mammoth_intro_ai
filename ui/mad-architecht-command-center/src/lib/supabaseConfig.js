export function resolveSupabasePublicKey(publishableKey = '', legacyKey = '') {
  const keys = [publishableKey.trim(), legacyKey.trim()]
  if (keys.some(key => key.startsWith('sb_secret_'))) {
    throw new Error('Supabase secret keys must not be configured in the frontend.')
  }
  return keys[0] || keys[1]
}
