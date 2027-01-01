const assert = require('node:assert/strict');
const { test } = require('node:test');
const { checkHttp } = require('../health-probes');

test('checkHttp marks successful responses as healthy and supplies an abort signal', async (t) => {
  const fetch = t.mock.method(global, 'fetch', async () => ({ status: 204 }));
  const healthy = await checkHttp('http://service.test/health');

  assert.equal(healthy.ok, true);
  assert.equal(fetch.mock.calls[0].arguments[1].method, 'GET');
  assert.ok(fetch.mock.calls[0].arguments[1].signal instanceof AbortSignal);
});

test('checkHttp reports server errors as unhealthy', async (t) => {
  t.mock.method(global, 'fetch', async () => ({ status: 503 }));
  const unhealthy = await checkHttp('http://service.test/health');
  assert.equal(unhealthy.ok, false);
});

test('checkHttp aborts a probe that exceeds its timeout', async (t) => {
  let aborted = false;
  t.mock.method(
    global,
    'fetch',
    (_url, { signal }) =>
      new Promise((_resolve, reject) => {
        signal.addEventListener(
          'abort',
          () => {
            aborted = true;
            const error = new Error('aborted');
            error.name = 'AbortError';
            reject(error);
          },
          { once: true },
        );
      }),
  );

  const result = await checkHttp('http://service.test/health', 20);
  assert.equal(aborted, true);
  assert.equal(result.ok, false);
  assert.ok(Number.isFinite(result.latencyMs) && result.latencyMs >= 0);
});
