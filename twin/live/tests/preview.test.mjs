import { test } from 'node:test';
import assert from 'node:assert/strict';
import { access, select, reader, backend } from '../tools/preview.mjs';
const request = {
  socket: { remoteAddress: '127.0.0.1' },
  method: 'GET',
  url: '/twin-status',
  headers: { host: '127.0.0.1:18765', 'sec-fetch-site': 'same-origin' },
};
test('loopback viewer blocks relaying orders, sessions and offsite requests', () => {
  assert.equal(access(request), true);
  for (const patch of [
    { url: '/v1/action' },
    { url: '/v1/connect' },
    { url: '/api.mjs' },
    { url: '/twin-data.json?a' },
    { socket: { remoteAddress: '192.168.1.20' } },
    { method: 'POST' },
    { headers: { host: 'foo.test:18765' } },
    { headers: { ...request.headers, origin: 'https://other.test' } },
    { headers: { ...request.headers, 'sec-fetch-site': 'cross-site' } },
  ])
    assert.equal(access({ ...request, ...patch }), false);
  assert.equal(
    access({
      ...request,
      url: '/twin',
      headers: { ...request.headers, 'sec-fetch-site': 'cross-site', 'sec-fetch-mode': 'navigate' },
    }),
    true,
  );
});
test('responses contain only telemetry needed for display', () => {
  const p = { x: 2, y: 1, yaw: 35, secret: true };
  const data = select({
    session: 'secret',
    mode: 'live',
    serverTime: 1,
    devices: { dog: { phase: 'ready', action: 'stand', session: 'secret' } },
    fleet: {
      dog: {
        at: 1,
        online: true,
        boot: 'secret',
        position: p,
        radar: { state: 'matched', source: 'secret', position: p },
        poseGap: { source: 'secret' },
      },
      ducks: [1],
    },
  });
  assert.equal(data.devices.dog.action, 'stand');
  assert.equal(data.fleet.dog.position.x, 2);
  assert.equal(JSON.stringify(data).includes('secret'), false);
});
test('the only fetches allowed are signed controller reads against its local listener', async () => {
  const got = [];
  const fn = reader(
    () => 'http://127.0.0.1:8765',
    async (url, o) => got.push([url, o.method]),
  );
  await fn('/v1/connect', { method: 'GET' });
  await fn('/v1/status', { method: 'GET' });
  for (const [url, method] of [
    ['/v1/action', 'POST'],
    ['/v1/status', 'POST'],
    ['http://other.test', 'GET'],
  ])
    await assert.rejects(fn(url, { method }));
  assert.equal(got.length, 2);
  assert.equal(got[1][0], 'http://127.0.0.1:8765/v1/status');
  const stub = (exe, args) =>
    args.includes('cwd') ? 'p16\nfcwd\nn/project\n' : 'p16\nf22\nn192.168.1.10:8765\n';
  assert.equal(backend(stub, '/project', ['192.168.1.10']), 'http://192.168.1.10:8765');
  assert.throws(() => backend(stub, '/other', ['192.168.1.10']));
  assert.throws(() => backend(stub, '/project', ['192.168.1.22']));
});
test('one in-flight status and retry with a fresh session, no cached position on error', async () => {
  const { telemetry } = await import('../tools/preview.mjs');
  let now = 0,
    calls = 0;
  const read = telemetry(
    async () => {
      const pass = ++calls;
      return {
        status: async () => {
          if (pass === 1) throw Error('offline');
          return { mode: 'live' };
        },
      };
    },
    () => now,
  );
  const a = read();
  assert.equal(a, read());
  await assert.rejects(a);
  const waiting = read();
  assert.equal(read(), waiting);
  assert.equal((await waiting).mode, 'live');
  now += 1000;
  assert.equal((await read()).mode, 'live');
  assert.equal(calls, 2);
});
test('serve only the approved static files; never return credentials or diagnostic text', async () => {
  const { view } = await import('../tools/preview.mjs');
  const serve = view(async () => {
    throw Error('sensitive failure');
  });
  const res = {
    setHeader() {},
    writeHead(s) {
      this.status = s;
      return this;
    },
    end(body) {
      this.body = body;
    },
  };
  for (const url of [
    '/twin',
    '/twin.mjs',
    '/twin.css',
    '/twin-data.json',
    '/twin-status',
    '/v1/status',
  ]) {
    await serve({ ...request, url }, res);
    assert.equal(res.status, url === '/twin-status' ? 503 : url === '/v1/status' ? 404 : 200);
    if (url === '/twin') assert.ok(res.body.includes('name="preview"'));
    if (res.status !== 200) assert.equal(res.body, undefined);
  }
  await view(async () => ({ mode: 'live' }))(request, res);
  assert.equal(res.status, 200);
  assert.deepEqual(JSON.parse(res.body), { mode: 'live' });
});
