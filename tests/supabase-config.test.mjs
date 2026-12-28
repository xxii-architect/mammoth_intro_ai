import assert from 'node:assert/strict'
import test from 'node:test'
import { resolveSupabasePublicKey } from '../ui/mad-architecht-command-center/src/lib/supabaseConfig.js'

test('prefers the publishable key while retaining the legacy frontend key', () => {
  assert.equal(resolveSupabasePublicKey('sb_publishable_fixture', 'legacy-fixture'), 'sb_publishable_fixture')
  assert.equal(resolveSupabasePublicKey('', 'legacy-fixture'), 'legacy-fixture')
  assert.equal(resolveSupabasePublicKey('  ', ' legacy-fixture '), 'legacy-fixture')
  assert.equal(resolveSupabasePublicKey(' sb_publishable_fixture ', ''), 'sb_publishable_fixture')
})

test('refuses secret keys even in the inactive frontend setting', () => {
  assert.throws(() => resolveSupabasePublicKey('sb_secret_fixture', ''), /must not/)
  assert.throws(() => resolveSupabasePublicKey('sb_publishable_fixture', 'sb_secret_fixture'), /must not/)
  assert.throws(() => resolveSupabasePublicKey('  sb_secret_fixture  ', ''), /must not/)
})
