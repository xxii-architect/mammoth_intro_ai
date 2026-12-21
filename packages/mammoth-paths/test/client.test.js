import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'

import {
  createPathsClient,
  createRunStore,
  createSseParser,
  hydrateRun,
  readRunEventStream,
  PathsError,
  reduceRunEvent,
} from '../src/index.js'

const RUN_ID = 'run-0123456789abcdef'
const ev = (seq, type, data = {}) => ({ contract: 'mammoth.run.v1', run_id: RUN_ID, seq, type, ts: 't', data })
const sse = (events) => events.map((e) => `event: ${e.type}\r\ndata: ${JSON.stringify(e)}\r\n\r\n`).join('')

test('tenant usage and integer microUSD ceilings preserve explicit scope without retries', async () => {
  const body = { contract: 'mammoth.tenant-usage.v1', invoice_verified: false }
  const memberships = { enabled: true, tenants: [{ tenant_id: 'tenant', name: 'Fixture', role: 'owner' }] }
  const { impl, calls } = fakeFetch({
    'GET /api/runtime/tenants': { body: memberships },
    'GET /api/runtime/tenant-usage': { body },
    'PUT /api/runtime/tenant-usage/policy': { body },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl, headers: { 'X-Mammoth-Tenant-ID': 'tenant' } })
  assert.deepEqual(await client.runtimeTenants(), memberships)
  assert.deepEqual(await client.tenantRuntimeUsage('tenant'), body)
  assert.deepEqual(await client.setTenantRuntimeLimits('tenant', { dailyTokenLimit: 0, dailyUsdLimitMicros: 1 }), body)
  assert.deepEqual(calls.at(-1).body, { tenant_id: 'tenant', daily_token_limit: 0, daily_usd_limit_micros: 1 })
  const count = calls.length
  for (const value of [true, -1, 0.1, '1', 1000000000001, undefined]) {
    assert.throws(() => client.setTenantRuntimeLimits('tenant', { dailyTokenLimit: null, dailyUsdLimitMicros: value }), TypeError)
  }
  assert.equal(calls.length, count)
})

test('tenant policy errors preserve update outcomes without retries', async () => {
  for (const outcome of ['saved', 'unknown', 'not_saved']) {
    const body = outcome === 'not_saved'
      ? { status: 'error', error: 'Tenant admission is not enabled; tenant policy was not changed.',
          code: 'tenant_admission_disabled', policy_outcome: outcome }
      : { status: 'error', error: 'Reload before making another change.', policy_outcome: outcome }
    const { impl, calls } = fakeFetch({ 'PUT /api/runtime/tenant-usage/policy': { status: 503, body } })
    const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
    await assert.rejects(client.setTenantRuntimeLimits('tenant', { dailyTokenLimit: 10, dailyUsdLimitMicros: null }),
      error => {
        assert.ok(error instanceof PathsError)
        assert.equal(error.status, 503)
        assert.deepEqual(error.payload, body)
        return true
      })
    assert.equal(calls.length, 1)
  }
})

test('tenant audit keeps explicit scope, bounded limits and errors without retries', async () => {
  const body = { contract: 'mammoth.tenant-audit.v1', tenant_id: 'tenant', events: [],
    coverage: 'recorded_tenant_events_only_not_all_platform_actions' }
  const { impl, calls } = fakeFetch({ 'GET /api/runtime/tenant-audit': { body } })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl,
    headers: { 'X-Mammoth-Tenant-ID': 'different-header-tenant' } })
  assert.deepEqual(await client.tenantAudit('tenant', { limit: 1 }), body)
  let query = new URL(calls.at(-1).url).searchParams
  assert.equal(query.get('tenant_id'), 'tenant')
  assert.equal(query.get('limit'), '1')
  assert.deepEqual(await client.tenantAudit('tenant'), body)
  query = new URL(calls.at(-1).url).searchParams
  assert.equal(query.get('limit'), '50')
  assert.deepEqual(await client.tenantAudit('tenant', { limit: 100 }), body)
  assert.equal(new URL(calls.at(-1).url).searchParams.get('limit'), '100')
  const count = calls.length
  for (const limit of [true, 0, 101, 1.5, '1', null]) {
    assert.throws(() => client.tenantAudit('tenant', { limit }), TypeError)
  }
  assert.equal(calls.length, count)
  for (const status of [403, 503]) {
    const payload = { error: 'Tenant audit unavailable or denied.' }
    const unavailable = fakeFetch({ 'GET /api/runtime/tenant-audit': { status, body: payload } })
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: unavailable.impl }).tenantAudit('tenant'),
      error => error instanceof PathsError && error.status === status && error.payload.error === payload.error)
    assert.equal(unavailable.calls.length, 1)
  }
})

test('runtime usage and explicit ceilings use matching wire fields without retries', async () => {
  const body = { contract: 'mammoth.runtime-usage.v1', daily_token_limit: 0,
    plan_daily_token_limit: 50000, effective_daily_token_limit: 0 }
  const { impl, calls } = fakeFetch({
    'GET /api/runtime/usage': { body },
    'PUT /api/runtime/usage/policy': { body },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  assert.deepEqual(await client.runtimeUsage(), body)
  for (const limit of [0, 100000000, null]) {
    assert.deepEqual(await client.setRuntimeTokenLimit(limit), body)
    assert.deepEqual(calls.at(-1).body, { daily_token_limit: limit })
  }
  const count = calls.length
  for (const limit of [true, -1, 100000001, '10', 0.1, undefined]) {
    assert.throws(() => client.setRuntimeTokenLimit(limit), TypeError)
  }
  assert.equal(calls.length, count)
})

test('document reviews preserve evidence and require explicit paid batch confirmation', async () => {
  const review = JSON.parse(readFileSync(new URL('../../../tests/fixtures/document-review-contract.json', import.meta.url))).review
  const id = review.id
  const body = { status: 'ok', review, deleted: id }
  const routes = {
    'POST /api/mammoth/document-reviews': { body },
    'GET /api/mammoth/document-reviews': { body: { status: 'ok', reviews: [review] } },
    'GET /api/mammoth/document-reviews/review-one': { body },
    'POST /api/mammoth/document-reviews/review-one/advance': { body },
    'POST /api/mammoth/document-reviews/review-one/synthesize': { body },
    'POST /api/mammoth/document-reviews/review-one/budget': { body },
    'DELETE /api/mammoth/document-reviews/review-one': { body },
  }
  const { impl, calls } = fakeFetch(Object.fromEntries(Object.entries(routes).map(([path, value]) => [path.replace('review-one', id), value])))
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  assert.deepEqual(await client.createDocumentReview('file-one', 'Check appendix.', { scope: 'atlas' }), body)
  assert.deepEqual(calls[0].body, { file_id: 'file-one', scope: 'atlas', goal: 'Check appendix.' })
  assert.deepEqual((await client.listDocumentReviews('file-one', { scope: 'atlas' })).reviews, [review])
  assert.deepEqual(await client.getDocumentReview(id), body)
  assert.throws(() => client.advanceDocumentReview(id), /confirmation/)
  assert.equal(calls.length, 3)
  assert.deepEqual(await client.advanceDocumentReview(id, { confirmModelUsage: true }), body)
  assert.deepEqual(calls[3].body, { confirm_model_usage: true })
  assert.throws(() => client.synthesizeDocumentReview(id), /confirmation/)
  assert.throws(() => client.extendDocumentReviewBudget(id, { expectedMaxTokens: 64000, maxTokens: 128000 }), /confirmation/)
  assert.equal(calls.length, 4)
  assert.deepEqual(await client.synthesizeDocumentReview(id, { confirmModelUsage: true }), body)
  assert.deepEqual(calls[4].body, { confirm_model_usage: true })
  assert.deepEqual(await client.extendDocumentReviewBudget(id, {
    expectedMaxTokens: 64000, maxTokens: 128000, confirmBudgetExtension: true,
  }), body)
  assert.deepEqual(calls[5].body, { expected_max_tokens: 64000, max_tokens: 128000, confirm_budget_extension: true })
  assert.deepEqual(await client.deleteDocumentReview(id), body)
})

test('document paging preserves offsets, scope and unverified coverage evidence', async () => {
  const body = { status: 'ok', sections: [{ chunk_index: 12, text: 'last appendix' }], total_chunks: 13,
    next_start: null, selection: { mode: 'sequential', selected_chunks: 1, total_chunks: 13, review_complete: false } }
  const { impl, calls } = fakeFetch({
    'GET /api/mammoth/files/file-one/content': { body },
    'GET /api/atlas/files/file-one/content': { body },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  assert.deepEqual(await client.readDocument('file-one', { start: 12, count: 1 }), body)
  assert.equal(new URL(calls[0].url).search, '?start=12&count=1')
  assert.deepEqual(await client.readDocument('file-one', { scope: 'atlas' }), body)
  assert.equal(new URL(calls[1].url).pathname, '/api/atlas/files/file-one/content')
  assert.equal(new URL(calls[1].url).search, '?start=0&count=6')
  assert.throws(() => client.readDocument('file-one', { scope: 'other' }), /scope/)
})

test('owner proposals preserve explicit deletion and optional acceptance without changing defaults', async () => {
  const { impl, calls } = fakeFetch({ 'POST /api/owner-executions': { body: { status: 'ok', execution: { id: 'exec-one' } } } })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  const acceptance = { expected_behavior: ['Config is loaded at root.'], regression_tests: ['tests/workspace-reliability.spec.js'] }
  const changes = [{ path: 'src/next.config.ts', delete: true }]
  await client.prepareOwnerExecution('owner/repo', changes, { baseSha: 'a'.repeat(40), profile: 'ui_browser', acceptance })
  assert.deepEqual(calls[0].body, {
    repo_context: { root: 'owner/repo' }, changes, base_sha: 'a'.repeat(40), profile: 'ui_browser', acceptance,
  })
  await client.prepareOwnerExecution('owner/repo', changes, { baseSha: 'a'.repeat(40), profile: 'python_unittest' })
  assert.equal(Object.hasOwn(calls[1].body, 'acceptance'), false)
})

test('SSE data errors fail explicitly instead of disappearing', () => {
  for (const payload of ['private malformed body', '[]', 'null', '1', '']) {
    const parser = createSseParser(() => assert.fail('Invalid data reached consumer'))
    assert.throws(() => parser.push(`data: ${payload}\n\n`),
      error => error.code === 'invalid_stream' && !error.message.includes('private malformed body'))
  }
})

test('SSE supports BOM, comments and all line endings across every chunk boundary', () => {
  for (const ending of ['\n', '\r\n', '\r']) {
    const text = `\ufeff: heartbeat${ending}${ending}data: {"text":"ok"}${ending}${ending}`
    for (let split = 0; split <= text.length; split += 1) {
      const out = []
      const parser = createSseParser(event => out.push(event))
      parser.push(text.slice(0, split))
      parser.push(text.slice(split))
      parser.end()
      assert.deepEqual(out, [{ text: 'ok' }])
    }
  }
})

test('malformed UTF-8 and parser failures release and cancel the response body', async () => {
  for (const bytes of [new Uint8Array([0xff]), new TextEncoder().encode('data: private malformed body\n\n')]) {
    let cancelled = false
    const body = new ReadableStream({
      start(controller) { controller.enqueue(bytes) },
      cancel() { cancelled = true },
    })
    await assert.rejects(readRunEventStream(new Response(body), () => {}),
      error => error.code === 'invalid_stream')
    assert.equal(cancelled, true)
    assert.equal(body.locked, false)
  }
})

test('truncated UTF-8 fails at EOF and callback errors retain their identity with transport cleanup', async () => {
  await assert.rejects(readRunEventStream(new Response(new Uint8Array([0xc3])), () => {}),
    error => error.code === 'invalid_stream')
  const expected = new Error('Consumer failed')
  let cancelled = false
  const body = new ReadableStream({
    start(controller) { controller.enqueue(new TextEncoder().encode(sse([ev(1, 'run.started')]))) },
    cancel() { cancelled = true },
  })
  await assert.rejects(readRunEventStream(new Response(body), () => { throw expected }),
    error => error === expected)
  assert.equal(cancelled, true)
  assert.equal(body.locked, false)
})

test('a terminal frame stops parsing trailing data even within the same transport chunk', async () => {
  const seen = []
  await readRunEventStream(new Response(sse([ev(1, 'run.completed')]) + 'data: ignored after terminal\n\n'),
    event => seen.push(event))
  assert.equal(seen.length, 1)
  assert.equal(seen[0].type, 'run.completed')
})

test('event envelopes reject coercion before reduction or callbacks', async () => {
  for (const fields of [
    { contract: 'mammoth.run.v2' }, { contract: null }, { type: '' }, { type: 3 },
    { run_id: '' }, { ts: '' }, { ts: null }, { data: [] }, { seq: true },
    { seq: '1' }, { seq: 0 }, { seq: 1.5 }, { seq: 9007199254740992 },
  ]) {
    const event = { ...ev(1, 'run.completed'), ...fields }
    assert.throws(() => reduceRunEvent(null, event), error => error.code === 'invalid_event')
    await assert.rejects(readRunEventStream(new Response(sse([event])), () => assert.fail('Invalid event leaked')),
      error => error.code === 'invalid_event')
  }
})

test('stream identity and sequence failures cannot reach consumer callbacks', async () => {
  for (const bad of [{ ...ev(2, 'run.completed'), run_id: 'other' }, ev(1, 'run.completed'), ev(3, 'run.completed')]) {
    const seen = []
    const usage = []
    const { impl } = fakeFetch({ 'POST /api/mammoth/runs': { sse: [ev(1, 'run.started'), bad] } })
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: impl, usageHook: item => usage.push(item) })
      .streamRun('go', { onEvent: event => seen.push(event) }),
    error => error instanceof PathsError && error.code === 'invalid_event')
    assert.equal(seen.length, 1)
    assert.equal(usage.length, 1)
  }
})

test('resumed streams bind to the requested run while additive event types remain supported', async () => {
  const { impl } = fakeFetch({
    'POST /api/mammoth/runs/expected/continue': { sse: [ev(9, 'run.completed')] },
    'POST /api/mammoth/runs': { sse: [ev(8, 'future.event', { extension: true }), ev(9, 'run.completed')] },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  await assert.rejects(client.continueRun('expected'), error => error.code === 'invalid_event')
  const events = await client.streamRun('go')
  assert.equal(events[0].type, 'future.event')
  assert.deepEqual(events[0].data, { extension: true })
})

test('saved recovery rejects malformed metadata and envelopes without executing', async () => {
  for (const fields of [
    { recursive: [] }, { failure_code: 4 }, { can_continue: 'false' }, { plan: [null] }, { diagnostics: [false] },
    { events: [{ ...ev(1, 'run.completed'), contract: 'mammoth.run.v2' }] },
    { events: [{ ...ev(1, 'run.completed'), ts: null }] },
    { events: [{ ...ev(1, 'run.completed'), type: '' }] },
  ]) {
    const snapshot = { id: RUN_ID, status: 'completed', events: [ev(1, 'run.completed')], ...fields }
    const { impl, calls } = fakeFetch({ [`GET /api/mammoth/runs/${RUN_ID}`]: { body: { run: snapshot } } })
    assert.throws(() => hydrateRun(snapshot), TypeError)
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: impl }).recoverRun(RUN_ID),
      error => error instanceof PathsError && error.code === 'invalid_snapshot')
    assert.equal(calls.length, 1)
    assert.equal(calls[0].init.method, 'GET')
  }
})

test('recursive options, stages, usage and snapshot recovery retain the existing contract', async () => {
  const recursive = { contract: 'mammoth.recursive.v1', stage: 'critic', iteration: 0,
    limits: { max_iterations: 2 }, usage: { tokens: 300 } }
  const { impl, calls } = fakeFetch({ 'POST /api/mammoth/runs': { sse: [
    ev(1, 'recursive.updated', recursive), ev(2, 'run.completed', { reply: 'Reviewed.', recursive }),
  ] } })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  const result = await client.run('Compare options', { recursive: { max_iterations: 1 } })
  assert.deepEqual(calls[0].body.recursive, { max_iterations: 1 })
  assert.deepEqual(result.state.recursive, recursive)
  const snapshot = { id: RUN_ID, status: 'completed', events: result.state.events, recursive }
  assert.deepEqual(hydrateRun(snapshot).recursive, recursive)
  await assert.rejects(client.run('Compare', { recursive: 'unlimited' }), TypeError)
})

test('approval terminal releases a held-open transport so the next approval can be submitted', async () => {
  let cancelled = false
  const approval = ev(1, 'approval.requested', { id: 'apr-held', tool: 'owner_execution_prepare' })
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(sse([approval, ev(2, 'run.awaiting_approval')])))
      // Intentionally no close: proxies may keep the response open after the terminal event.
    },
    cancel() { cancelled = true },
  })
  const events = []
  await readRunEventStream(new Response(body), event => events.push(event))
  assert.equal(cancelled, true)
  assert.equal(body.locked, false)
  assert.deepEqual(events.map(event => event.type), ['approval.requested', 'run.awaiting_approval'])
})

test('saved snapshot recovery is GET-only and authoritative over historical approval events', async () => {
  const approval = { id: 'apr-1', tool: 'owner_execution_run', args: {} }
  const snapshot = {
    id: RUN_ID, status: 'cancelled', reply: '', pending_approval: null, can_continue: false,
    progress: { stage: 'proposal', goal_met: false },
    events: [ev(1, 'approval.requested', approval), ev(2, 'run.awaiting_approval')],
  }
  const { impl, calls } = fakeFetch({ [`GET /api/mammoth/runs/${RUN_ID}`]: { body: { run: snapshot } } })
  const state = await createPathsClient({ baseUrl: 'https://x.test', fetch: impl }).recoverRun(RUN_ID)
  assert.equal(state.status, 'cancelled')
  assert.equal(state.approval, null)
  assert.equal(state.can_continue, false)
  assert.deepEqual(state.progress, snapshot.progress)
  assert.equal(state.events.length, 2)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].init.method, 'GET')
  assert.equal(new URL(calls[0].url).search, '')
  assert.equal(snapshot.events[0].data.id, 'apr-1')
  assert.equal(hydrateRun({ ...snapshot, status: 'awaiting_approval', pending_approval: approval }).approval.id, 'apr-1')
})

test('snapshot recovery rejects unavailable, mismatched and malformed histories without executing', async () => {
  const snapshot = { id: RUN_ID, status: 'completed', events: [ev(1, 'run.completed')] }
  for (const events of [[ev(2, 'run.started'), ev(1, 'run.completed')], [ev(1, 'run.started'), ev(1, 'run.completed')],
    [{ ...ev(1, 'run.started'), run_id: 'other' }], [null], [{ ...ev(1, 'run.started'), data: [] }],
    [ev(2, 'run.completed')], [ev(1, 'run.started'), ev(3, 'run.completed')]]) {
    assert.throws(() => hydrateRun({ ...snapshot, events }), TypeError)
  }
  for (const fields of [{ plan: {} }, { diagnostics: 'none' }, { pending_approval: [] }, { progress: [] }, { reply: 5 }]) {
    assert.throws(() => hydrateRun({ ...snapshot, ...fields }), TypeError)
  }
  for (const body of [{ run: { ...snapshot, id: 'other' } }, { run: { ...snapshot, status: 'invented' } }]) {
    const fetch = fakeFetch({ [`GET /api/mammoth/runs/${RUN_ID}`]: { body } })
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: fetch.impl }).recoverRun(RUN_ID),
      error => error instanceof PathsError && error.code === 'invalid_snapshot')
    assert.equal(fetch.calls.length, 1)
  }
  const fetch = fakeFetch({})
  await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: fetch.impl }).recoverRun(RUN_ID),
    error => error instanceof PathsError && error.status === 404)
})

test('replay is idempotent and cross-run or out-of-order events cannot corrupt a view', () => {
  const first = reduceRunEvent(null, ev(1, 'message.delta', { text: 'one' }))
  assert.equal(reduceRunEvent(first, ev(1, 'message.delta', { text: 'one' })), first)
  const third = reduceRunEvent(first, ev(3, 'message.delta', { text: 'three' }))
  assert.throws(() => reduceRunEvent(third, ev(2, 'message.delta', { text: 'two' })), /out of order/)
  assert.throws(() => reduceRunEvent(first, { ...ev(2, 'run.completed'), run_id: 'other' }), /different runs/)
  const approval = reduceRunEvent(first, ev(2, 'approval.requested', { id: 'apr' }))
  const cancelled = reduceRunEvent(approval, ev(3, 'run.cancelled'))
  assert.equal(cancelled.approval, null)
  assert.equal(cancelled.can_continue, false)
})

function fakeFetch(routes) {
  const calls = []
  const impl = async (url, init) => {
    const { pathname } = new URL(url)
    calls.push({ url, pathname, init, body: init.body ? JSON.parse(init.body) : undefined })
    const route = routes[`${init.method} ${pathname}`]
    if (!route) return new Response(JSON.stringify({ status: 'error', error: 'nope' }), { status: 404 })
    if (route.sse) {
      const text = sse(route.sse)
      const stream = new ReadableStream({
        start(controller) {
          const bytes = new TextEncoder().encode(text)
          // Split mid-frame to exercise buffering.
          controller.enqueue(bytes.slice(0, 7))
          controller.enqueue(bytes.slice(7))
          controller.close()
        },
      })
      return new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
    }
    return new Response(JSON.stringify(route.body), { status: route.status || 200 })
  }
  return { impl, calls }
}

test('JSON object endpoints reject malformed success payloads without echoing bodies', async () => {
  const usage = []
  for (const payload of [null, false, 0, 'private text', [], [{}]]) {
    const { impl } = fakeFetch({ 'GET /api/mammoth/tools': { body: payload } })
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: impl, usageHook: item => usage.push(item) }).tools(),
      error => error instanceof PathsError && error.status === 200 && error.code === 'invalid_response' &&
        !error.message.includes('private text'))
  }
  assert.equal(usage.length, 6)
  assert.ok(usage.every(item => item.status === 200))
  const payload = { tools: [], extension: { zero: 0 } }
  const { impl } = fakeFetch({ 'GET /api/mammoth/tools': { body: payload } })
  assert.deepEqual(await createPathsClient({ baseUrl: 'https://x.test', fetch: impl }).tools(), payload)
})

test('list endpoints require arrays of objects but preserve real empty lists and extensions', async () => {
  for (const [path, method] of [['tasks', 'listTasks'], ['notes', 'listNotes'], ['buildlog', 'listBuildLog']]) {
    for (const payload of [null, {}, '', [null], ['record'], [1], [[]]]) {
      const { impl } = fakeFetch({ [`GET /api/${path}`]: { body: payload } })
      await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: impl })[method](),
        error => error instanceof PathsError && error.code === 'invalid_response')
    }
    for (const payload of [[], [{ id: 'one', extra: false }]]) {
      const { impl } = fakeFetch({ [`GET /api/${path}`]: { body: payload } })
      assert.deepEqual(await createPathsClient({ baseUrl: 'https://x.test', fetch: impl })[method](), payload)
    }
  }
})

test('invalid JSON and empty successful bodies fail explicitly without body disclosure', async () => {
  for (const raw of ['', ' ', '{"unfinished":', 'private upstream failure']) {
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: async () => new Response(raw) }).tools(),
      error => error instanceof PathsError && error.status === 200 && error.code === 'invalid_response' &&
        !error.message.includes('private upstream failure'))
  }
})

test('run envelopes reject missing and invalid records instead of defaulting empty', async () => {
  for (const payload of [{}, { run: null }, { run: [] }, { run: 'record' }]) {
    const { impl } = fakeFetch({ 'GET /api/mammoth/runs/run-one': { body: payload } })
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: impl }).getRun('run-one'),
      error => error instanceof PathsError && error.code === 'invalid_response')
  }
  for (const payload of [{}, { runs: null }, { runs: {} }, { runs: [null] }]) {
    const { impl } = fakeFetch({ 'GET /api/mammoth/runs': { body: payload } })
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: impl }).listRuns(),
      error => error instanceof PathsError && error.code === 'invalid_response')
  }
  const { impl } = fakeFetch({ 'GET /api/mammoth/runs': { body: { runs: [] } } })
  assert.deepEqual(await createPathsClient({ baseUrl: 'https://x.test', fetch: impl }).listRuns(), [])
})

test('workspace run context is additive and preserves explicit empty values', async () => {
  const { impl, calls } = fakeFetch({ 'POST /api/mammoth/runs': { sse: [ev(1, 'run.completed')] } })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  const history = [{ role: 'user', text: 'Read the actual module' }]
  await client.run('Review', { surface: 'agent_workspace', task: 'analyze_codebase', history, attachedFileIds: ['file-1'] })
  assert.deepEqual(calls[0].body, {
    message: 'Review', agent_id: 'assistant', approval_mode: 'tools',
    surface: 'agent_workspace', task: 'analyze_codebase', history, attached_file_ids: ['file-1'],
  })
  await client.run('Empty', { task: '', history: [], attachedFileIds: [] })
  assert.deepEqual(calls[1].body.history, [])
  assert.deepEqual(calls[1].body.attached_file_ids, [])
  assert.equal(calls[1].body.task, '')
  await client.run('Original')
  assert.deepEqual(calls[2].body, { message: 'Original', agent_id: 'assistant', approval_mode: 'tools' })
})

test('invalid workspace context fails before network', () => {
  const { impl, calls } = fakeFetch({})
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  for (const options of [{ surface: 'operator' }, { task: {} }, { history: 'private text' },
    { history: [null] }, { attachedFileIds: 'file-1' }, { attachedFileIds: [1] }]) {
    assert.throws(() => client.streamRun('Review', options), TypeError)
  }
  assert.equal(calls.length, 0)
})

test('stream denials preserve backend detail, message, code and payload', async () => {
  for (const payload of [
    { status: 'error', code: 'repo_access_denied', message: 'Select your own repository.' },
    { detail: 'Sign in required.', code: 'auth_required' },
  ]) {
    const { impl } = fakeFetch({ 'POST /api/mammoth/runs': { status: 403, body: payload } })
    await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: impl }).run('Read'),
      error => error instanceof PathsError && error.status === 403 && error.code === payload.code &&
        error.message === (payload.message || payload.detail) && JSON.stringify(error.payload) === JSON.stringify(payload))
  }
})

test('owner execution methods preserve explicit approval payloads and backend denial', async () => {
  const id = `exec-${'a'.repeat(24)}`
  const routes = Object.fromEntries([
    ['GET', '/api/owner-executions/capabilities'], ['POST', '/api/owner-executions'],
    ['GET', `/api/owner-executions/${id}`], ['POST', `/api/owner-executions/${id}/approve`],
    ['POST', `/api/owner-executions/${id}/cancel`],
    ['POST', `/api/owner-executions/${id}/apply`],
  ].map(([method, path]) => [`${method} ${path}`, { body: { status: 'ok', execution: { id } } }]))
  const fetch = fakeFetch(routes)
  const client = createPathsClient({ baseUrl: 'http://localhost', fetch: fetch.impl })
  await client.ownerExecutionCapabilities('owner/repo')
  await client.prepareOwnerExecution('owner/repo', [{ path: 'app.py', content: 'pass\n' }], { baseSha: 'b'.repeat(40), profile: 'python_unittest' })
  await client.getOwnerExecution(id)
  await client.approveOwnerExecution(id, { repo: 'owner/repo', approvalDigest: 'c'.repeat(64) })
  await client.cancelOwnerExecution(id)
  await client.applyOwnerExecution(id, { repo: 'owner/repo', approvalDigest: 'd'.repeat(64) })
  assert.equal(new URL(fetch.calls[0].url).searchParams.get('repo'), 'owner/repo')
  assert.deepEqual(fetch.calls[1].body.repo_context, { root: 'owner/repo' })
  assert.equal(fetch.calls[1].body.base_sha, 'b'.repeat(40))
  assert.equal(fetch.calls[3].body.approval_digest, 'c'.repeat(64))
  assert.equal(fetch.calls[5].body.approval_digest, 'd'.repeat(64))
  routes['GET /api/owner-executions/capabilities'] = { status: 403, body: { error: 'Owner only', code: 'admin_required' } }
  await assert.rejects(client.ownerExecutionCapabilities(), error => error instanceof PathsError && error.status === 403)
})

test('sse parser handles CRLF, split chunks, and multi-line data', () => {
  const out = []
  const parser = createSseParser((d) => out.push(d))
  parser.push('data: {"a":\r\n')
  parser.push('data: 1}\r\n\r\ndata: {"b"')
  parser.push(': 2}')
  parser.end()
  assert.deepEqual(out, [{ a: 1 }, { b: 2 }])
})

test('reducer folds a run without mutating input', () => {
  const s1 = reduceRunEvent(null, ev(1, 'run.started', { tools: ['docs_search'] }))
  const s2 = reduceRunEvent(s1, ev(2, 'plan.updated', { plan: [{ title: 'Look', status: 'pending' }] }))
  const s3 = reduceRunEvent(s2, ev(3, 'run.completed', { reply: 'Done well' }))
  assert.equal(s1.events.length, 1)
  assert.equal(s3.status, 'completed')
  assert.equal(s3.reply, 'Done well')
  assert.deepEqual(s3.tools, ['docs_search'])
})

test('run store notifies subscribers', () => {
  const store = createRunStore()
  let calls = 0
  const off = store.subscribe(() => { calls += 1 })
  store.dispatch(ev(1, 'run.started'))
  off()
  store.dispatch(ev(2, 'run.cancelled'))
  assert.equal(calls, 1)
  assert.equal(store.getSnapshot().status, 'cancelled')
})

test('run completes and sends auth + contract headers', async () => {
  const { impl, calls } = fakeFetch({
    'POST /api/mammoth/runs': { sse: [ev(1, 'run.started'), ev(2, 'tool.call', { tool: 'docs_search', call_id: 'c1' }), ev(3, 'run.completed', { reply: 'Hi' })] },
  })
  const usage = []
  const client = createPathsClient({ baseUrl: 'https://x.test/api/', token: 't1', fetch: impl, usageHook: (u) => usage.push(u) })
  const result = await client.run('hello', { repo: 'owner/repo' })
  assert.equal(result.status, 'completed')
  assert.equal(result.reply, 'Hi')
  assert.equal(result.runId, RUN_ID)
  assert.equal(calls[0].url, 'https://x.test/api/mammoth/runs')
  assert.equal(calls[0].init.headers.Authorization, 'Bearer t1')
  assert.equal(calls[0].init.headers['X-Mammoth-Contract'], 'mammoth.paths.v1')
  assert.deepEqual(calls[0].body, { message: 'hello', agent_id: 'assistant', approval_mode: 'tools', repo_context: { root: 'owner/repo' } })
  assert.equal(usage[0].surface, 'mind')
})

test('run resumes through approval policy', async () => {
  const { impl, calls } = fakeFetch({
    'POST /api/mammoth/runs': { sse: [ev(1, 'approval.requested', { id: 'apr-1', tool: 'x' }), ev(2, 'run.awaiting_approval', { approval_id: 'apr-1' })] },
    [`POST /api/mammoth/runs/${RUN_ID}/approval`]: { sse: [ev(3, 'approval.resolved', {}), ev(4, 'run.completed', { reply: 'ok' })] },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  const result = await client.run('go', { approve: async (a) => a.tool === 'x' })
  assert.equal(result.status, 'completed')
  assert.deepEqual(calls[1].body, { approval_id: 'apr-1', decision: 'approve', note: '' })
})

test('run without policy stops at approval', async () => {
  const { impl } = fakeFetch({
    'POST /api/mammoth/runs': { sse: [ev(1, 'approval.requested', { id: 'apr-1', tool: 'x' }), ev(2, 'run.awaiting_approval', {})] },
  })
  const result = await createPathsClient({ baseUrl: 'https://x.test', fetch: impl }).run('go')
  assert.equal(result.status, 'awaiting_approval')
  assert.equal(result.pendingApproval.id, 'apr-1')
})

test('required result and evidence survive SDK streaming and reduction', async () => {
  const progress = { goal: 'applied', stage: 'proposal', goal_met: false, blocker: 'Not approved.' }
  const { impl, calls } = fakeFetch({
    'POST /api/mammoth/runs': { sse: [ev(1, 'run.partial', { reply: 'Incomplete', code: 'missing_evidence', progress })] },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  const result = await client.run('Apply this change', { completionGoal: 'applied', repo: 'owner/repo' })
  assert.equal(calls[0].body.completion_goal, 'applied')
  assert.equal(result.status, 'partial')
  assert.deepEqual(result.progress, progress)
  assert.deepEqual(result.state.progress, progress)
  assert.equal(result.state.failure_code, 'missing_evidence')
  assert.throws(() => client.streamRun('Invalid', { completionGoal: 'anything' }), TypeError)
  assert.equal(calls.length, 1)
})

test('errors surface as PathsError with code', async () => {
  const { impl } = fakeFetch({
    'GET /api/buildlog': { status: 403, body: { status: 'error', error: 'Needs pro', code: 'tier_required' } },
    'POST /api/mammoth/repo-sources': { body: { status: 'error', error: 'private', code: 'platform_denied' } },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  await assert.rejects(client.listBuildLog(), (e) => e instanceof PathsError && e.status === 403 && e.code === 'tier_required')
  await assert.rejects(client.connectRepo('a/b'), (e) => e.code === 'platform_denied')
})

test('path segments are escaped and getToken is used', async () => {
  const { impl, calls } = fakeFetch({ 'DELETE /api/notes/a%2Fb': { body: { status: 'ok' } } })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl, getToken: async () => 'fresh' })
  await client.deleteNote('a/b')
  assert.equal(calls[0].pathname, '/api/notes/a%2Fb')
  assert.equal(calls[0].init.headers.Authorization, 'Bearer fresh')
})

test('rejects non-http base urls', () => {
  assert.throws(() => createPathsClient({ baseUrl: 'ftp://x' }), TypeError)
})

test('tasks and artifacts preserve route, payload, contract and metering parity', async () => {
  const artifact = { id: 'patch #1', body: 'Proposal', lineage: { base_sha: 'a'.repeat(40) } }
  const task = { id: 'card', status: 'in_progress' }
  const { impl, calls } = fakeFetch({
    'GET /api/tasks': { body: [task] },
    'POST /api/tasks': { body: task },
    'GET /api/workspace/artifacts': { body: { artifacts: [artifact], categories: [] } },
    'POST /api/workspace/artifacts': { body: { status: 'ok', artifact } },
    'GET /api/workspace/artifacts/patch%20%231/run': { body: { status: 'ok', task } },
    'DELETE /api/workspace/artifacts/patch%20%231': { body: { status: 'ok', removed: true } },
    'DELETE /api/workspace/artifacts': { body: { status: 'ok', cleared: 1 } },
  })
  const usage = []
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl, token: 'test-only', usageHook: u => usage.push(u) })
  assert.deepEqual(await client.listTasks(), [task])
  assert.deepEqual(await client.saveTask(task), task)
  assert.deepEqual((await client.listArtifacts()).artifacts, [artifact])
  assert.deepEqual((await client.saveArtifact(artifact)).artifact, artifact)
  assert.deepEqual((await client.getArtifactRun(artifact.id)).task, task)
  assert.equal((await client.deleteArtifact(artifact.id)).removed, true)
  assert.equal((await client.clearArtifacts()).cleared, 1)
  assert.deepEqual(calls.map(call => `${call.init.method} ${call.pathname}`), [
    'GET /api/tasks', 'POST /api/tasks', 'GET /api/workspace/artifacts', 'POST /api/workspace/artifacts',
    'GET /api/workspace/artifacts/patch%20%231/run', 'DELETE /api/workspace/artifacts/patch%20%231', 'DELETE /api/workspace/artifacts',
  ])
  assert.deepEqual(calls[1].body, task)
  assert.deepEqual(calls[3].body, artifact)
  assert.deepEqual(usage.map(item => item.surface), ['tasks', 'tasks', ...Array(5).fill('artifacts')])
  assert.ok(calls.every(call => call.init.headers['X-Mammoth-Contract'] === 'mammoth.paths.v1'))
  const failing = fakeFetch({ 'POST /api/tasks': { status: 409, body: { status: 'error', error: 'Run-backed tasks are read-only.' } } })
  await assert.rejects(createPathsClient({ baseUrl: 'https://x.test', fetch: failing.impl }).saveTask(task),
    error => error instanceof PathsError && error.status === 409)
})

test('partial and failed outcomes retain continuation state and diagnostics', () => {
  let run = reduceRunEvent(null, ev(1, 'model.completed', { finish_reason: 'length', usage: { total_tokens: 12 } }))
  run = reduceRunEvent(run, ev(2, 'run.partial', { reply: 'Saved', code: 'step_limit', can_continue: true }))
  assert.equal(run.status, 'partial')
  assert.equal(run.can_continue, true)
  assert.equal(run.diagnostics[0].usage.total_tokens, 12)
  run = reduceRunEvent(run, ev(3, 'run.continued'))
  assert.equal(run.status, 'running')
  assert.equal(run.reply, '')
  assert.equal(run.can_continue, false)
  run = reduceRunEvent(run, ev(4, 'run.failed', { error: 'Invalid response', code: 'invalid_response', can_continue: true }))
  assert.equal(run.status, 'failed')
  assert.equal(run.failure_code, 'invalid_response')
})

test('continuation is explicit and partial does not auto-retry or approve', async () => {
  const { impl, calls } = fakeFetch({
    'POST /api/mammoth/runs': { sse: [ev(1, 'run.partial', { reply: 'Saved', can_continue: true })] },
    [`POST /api/mammoth/runs/${RUN_ID}/continue`]: { sse: [ev(2, 'run.continued'), ev(3, 'run.completed', { reply: 'Done' })] },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  const result = await client.run('go')
  assert.equal(result.status, 'partial')
  assert.equal(calls.length, 1)
  const events = await client.continueRun(RUN_ID)
  assert.equal(events.at(-1).data.reply, 'Done')
  assert.deepEqual(calls[1].body, {})
})

test('premature stream end is explicit rather than a running success result', async () => {
  const { impl } = fakeFetch({
    'POST /api/mammoth/runs': { sse: [ev(1, 'run.started')] },
  })
  const client = createPathsClient({ baseUrl: 'https://x.test', fetch: impl })
  await assert.rejects(client.run('go'), error => error instanceof PathsError && /before a terminal event/.test(error.message))
})
