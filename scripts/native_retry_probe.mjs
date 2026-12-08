/** Read-only, credential-free probe of an installed official DSH retry executor.
 * Usage: JSON RateLimitPolicy on stdin | node native_retry_probe.mjs <npm-prefix>
 * Only timers and the agent event store are virtual. No provider or Bot calls.
 * This is a test harness, not a DSH plugin or an installed-package patch.
 */
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

assert.equal(process.argv.length, 3, 'Provide the npm prefix of the runtime to verify');
const root = resolve(process.argv[2], 'node_modules/@deepseek-ai');
const retryModule = pathToFileURL(resolve(root, 'dsh-llm-retry/lib/index.js')).href;
const policyModule = pathToFileURL(resolve(root, 'dsh-llm/lib/index.js')).href;
const { apply } = await import(retryModule);
const { resolveRetryPolicy } = await import(policyModule);
const { version } = JSON.parse(await readFile(resolve(root, 'dsh-llm-retry/package.json')));
const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const input = JSON.parse(Buffer.concat(chunks).toString('utf8'));
const config = {
  mode: 'normal', maxRetries: input.max_rate_limit_retries,
  retryableCodes: ['RATE_LIMIT', 'TIMEOUT', 'TRANSPORT', 'SERVER', 'EMPTY_RESPONSE'],
  backoff: {
    initialDelayMs: input.base_backoff_seconds * 1000,
    maxDelayMs: input.max_backoff_seconds * 1000,
    jitterRatio: input.jitter_ratio,
  },
};
const policy = resolveRetryPolicy(config, 'probe.retryPolicy');
assert.equal(policy.mode, 'normal');
assert.ok(policy.maxRetries >= 4);
const results = [];

async function scenario(name, run, { random = 0.5, advance = true } = {}) {
  const savedSet = globalThis.setTimeout;
  const savedClear = globalThis.clearTimeout;
  const pending = new Set();
  const events = [];
  const waits = [];
  let elapsed = 0;
  let listener;
  let dispose;
  globalThis.setTimeout = (callback, delay) => {
    const handle = {};
    pending.add(handle);
    waits.push(delay);
    if (advance) queueMicrotask(() => {
      if (!pending.delete(handle)) return;
      elapsed += delay;
      callback();
    });
    return handle;
  };
  globalThis.clearTimeout = handle => pending.delete(handle);
  const controller = new AbortController();
  const session = { events, append: (type, data) => events.push({ type, data }) };
  try {
    apply({
      on(name, fn) {
        assert.equal(name, 'agent/request-error');
        listener = fn;
        return () => {};
      },
      effect(fn) { dispose = fn(); },
      logger: { warn() { throw new Error('unexpected always-mode warning'); } },
    }, {}, { random: () => random });
    const fail = (failure = { code: 'RATE_LIMIT', message: 'synthetic 429' }, step = 1) =>
      listener({ agent: { session }, turn: 1, step, provider: 'fixture', failure,
        retryPolicy: policy, signal: controller.signal }, async () => undefined);
    await run({ fail, events, waits, controller, dispose, elapsed: () => elapsed });
    results.push({ name, passed: true, waits_ms: waits, virtual_elapsed_ms: elapsed });
  } finally {
    try { if (dispose) await dispose(); }
    finally {
      globalThis.setTimeout = savedSet;
      globalThis.clearTimeout = savedClear;
    }
  }
  assert.equal(pending.size, 0, 'no abandoned retry timer');
}

await scenario('minute_quota_recovers_on_same_step', async ({ fail, events, elapsed }) => {
  let requests = 0;
  do {
    requests++;
    assert.deepEqual(await fail(), { kind: 'retry' });
  } while (elapsed() < 60_000);
  requests++; // simulated next model request succeeds after the minute window
  assert.equal(requests, 5);
  assert.equal(elapsed(), 75_000);
  assert.equal(events.filter(e => e.type === 'llm/retry-started').length, 4);
  assert.equal(new Set(events.map(e => e.data.step)).size, 1);
});

await scenario('persistent_429_stops_then_new_step_gets_fresh_budget', async ({ fail, waits }) => {
  for (let attempt = 0; attempt < policy.maxRetries; attempt++)
    assert.deepEqual(await fail(), { kind: 'retry' });
  assert.equal(await fail(), undefined);
  assert.equal(waits.length, policy.maxRetries);
  assert.equal(waits.reduce((a, b) => a + b, 0), 155_000);
  assert.deepEqual(await fail(undefined, 2), { kind: 'retry' });
  assert.equal(waits.at(-1), 5_000);
});

await scenario('typed_retry_after_90s_honored', async ({ fail, waits }) => {
  assert.deepEqual(await fail({ code: 'RATE_LIMIT', providerRetryAfterMs: 90_000 }),
    { kind: 'retry' });
  assert.deepEqual(waits, [90_000]);
});

await scenario('over_cap_hint_not_retried_early', async ({ fail, waits }) => {
  assert.equal(await fail({ code: 'RATE_LIMIT', providerRetryAfterMs: 120_001 }), undefined);
  assert.deepEqual(waits, []);
});

await scenario('permanent_failures_not_replayed', async ({ fail, waits }) => {
  for (const code of ['AUTH', 'INVALID_REQUEST', 'QUOTA_EXCEEDED', 'ABORTED', 'UNKNOWN'])
    assert.equal(await fail({ code, message: 'synthetic failure' }), undefined);
  assert.deepEqual(waits, []);
});

await scenario('transient_model_request_codes_recover', async ({ fail, waits }) => {
  for (const [index, code] of ['TIMEOUT', 'TRANSPORT', 'SERVER', 'EMPTY_RESPONSE'].entries())
    assert.deepEqual(await fail({ code, message: 'synthetic failure' }, index + 1),
      { kind: 'retry' });
  assert.deepEqual(waits, [5000, 5000, 5000, 5000]);
});

await scenario('user_cancel_interrupts_wait', async ({ fail, controller, events }) => {
  const pending = fail();
  controller.abort();
  assert.equal(await pending, undefined);
  assert.equal(events.filter(e => e.type === 'llm/retry-started').length, 0);
}, { advance: false });

await scenario('runtime_disposal_interrupts_wait', async ({ fail, dispose, events }) => {
  const pending = fail();
  await dispose();
  assert.equal(await pending, undefined);
  assert.equal(events.filter(e => e.type === 'llm/retry-started').length, 0);
}, { advance: false });

for (const random of [0, 1]) await scenario(`jitter_boundary_${random}`,
  async ({ fail, elapsed }) => {
    for (let attempt = 0; attempt < policy.maxRetries; attempt++) await fail();
    assert.equal(elapsed(), 155_000 * (1 - policy.jitterRatio + 2 * policy.jitterRatio * random));
    assert.ok(elapsed() > 60_000 && elapsed() < 240_000);
  }, { random });

process.stdout.write(JSON.stringify({
  runtime_retry_version: version, kind: 'native_executor_virtual_time',
  live_provider_requests: 0, checks_passed: results.length, results,
}, null, 2) + '\n');
