import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync, symlinkSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
const install = fileURLToPath(new URL('../tools/install.mjs', import.meta.url));
const files = {
  'index.html': '<html>孪生</html>',
  'twin.css': 'h1 {}',
  'twin.mjs': 'export {}',
  'twin-data.json': '{"ok":true}',
};

function project(t) {
  const cwd = mkdtempSync(join(tmpdir(), 'twin-test-'));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const root = join(cwd, 'remote');
  const put = (path, body) => writeFileSync(join(root, path), body);
  const get = (path) => readFileSync(join(root, path), 'utf8');
  for (const path of ['server', 'web', '.local', '../dist/web'])
    mkdirSync(join(root, path), { recursive: true });
  const route = readFileSync(
    process.env.REMOTE_WEB || new URL('../remote/server/web.mjs', import.meta.url),
    'utf8',
  );
  put('server/web.mjs', route);
  put('server/phone.mjs', 'export function phoneQR(){return null}');
  put('web/index.html', '<div><h2>园区保洁</h2><p id="dog-state">L2U 机器狗</p></div>');
  put('web/style.css', '[hidden] { display:none!important }\n');
  for (const [name, body] of Object.entries(files)) put('../dist/web/' + name, body);
  const run = (path = root) => spawnSync(process.execPath, [install, path], { cwd, encoding: 'utf8' });
  return { root, run, get, put };
}

async function loadRouter(root) {
  const { servePage } = await import(pathToFileURL(join(root, 'server/web.mjs')));
  return async (url, { socket = {}, headers = {} } = {}) => {
    const response = {};
    const ok = await servePage(
      {
        url,
        method: 'GET',
        socket: { localAddress: '192.168.8.9', localPort: 8765, remoteAddress: '192.168.8.9', ...socket },
        headers: { host: '192.168.8.9:8765', ...headers },
      },
      {
        writeHead(code, headers) {
          response.headers = headers;
          response.code = code;
          return this;
        },
        end(bytes) {
          response.body = bytes.toString();
        },
      },
    );
    return ok ? response : null;
  };
}

test('route allowlist, MIME types, CSP, old process and repeat install', async (t) => {
  const { root, run, get, put } = project(t);
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  assert.match(get('web/index.html'), /id="twin-link" hidden/);
  assert.match(get('web/style.css'), /#twin-link/);
  const page = await loadRouter(root);
  for (const url of ['/', '/connect']) {
    const { body } = await page(url);
    assert.match(body, /id="twin-link" href="\/twin" target="_blank" rel="noopener"/);
    assert.equal((body.match(/href="\/twin"/g) || []).length, 1);
  }
  for (const [url, name, type] of [
    ['/twin', 'index.html', 'text/html'],
    ['/twin.css', 'twin.css', 'text/css'],
    ['/twin.mjs', 'twin.mjs', 'text/javascript'],
    ['/twin-data.json', 'twin-data.json', 'application/json'],
  ]) {
    const { body, code, headers } = await page(url);
    assert.equal(code, 200);
    assert.equal(body, files[name]);
    assert.equal(headers['Content-Type'], type + '; charset=utf-8');
    assert.match(
      headers['Content-Security-Policy'],
      /script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'/,
    );
  }
  for (const url of [
    '/twin/',
    '/twin?x=1',
    '/web/twin/index.html',
    '/twin/../api.mjs',
    '/.installed-sha256',
    '/twin.js',
  ])
    assert.equal(await page(url), null);
  const before = ['web/index.html', 'web/style.css', 'server/web.mjs'].map(get);
  assert.equal(run().status, 0);
  assert.deepEqual(['web/index.html', 'web/style.css', 'server/web.mjs'].map(get), before);
  put('../dist/web/twin.mjs', 'export const next=1');
  assert.equal(run().status, 0);
  assert.equal(get('.local/twin/twin.mjs'), 'export const next=1');
});
test('refuses changes to owned files, including those changed after first install', (t) => {
  const { get, put, run } = project(t);
  assert.equal(run().status, 0);
  put('.local/twin/twin.mjs', 'edited');
  put('../dist/web/twin.css', 'h1 {color:red}');
  assert.notEqual(run().status, 0);
  assert.equal(get('.local/twin/twin.mjs'), 'edited');
  assert.equal(get('.local/twin/twin.css'), files['twin.css']);
});
test('unknown template, unrelated target, symlink and relative roots are refused before changes', (t) => {
  const { root, get, put, run } = project(t);
  const original = get('web/index.html');
  const route = get('server/web.mjs');
  assert.notEqual(run('remote').status, 0);
  put('web/index.html', 'unrelated');
  assert.notEqual(run().status, 0);
  put('web/index.html', original);
  symlinkSync(join(root, '..', 'dist', 'web'), join(root, '.local', 'twin'), 'dir');
  assert.notEqual(run().status, 0);
  assert.equal(get('server/web.mjs'), route);
  assert.equal(get('web/index.html'), original);
});
test('does not claim an existing unrelated directory', (t) => {
  const { root, get, put, run } = project(t);
  mkdirSync(join(root, '.local', 'twin'));
  put('.local/twin/twin.mjs', 'mine');
  assert.notEqual(run().status, 0);
  assert.equal(get('.local/twin/twin.mjs'), 'mine');
  assert.doesNotMatch(get('web/index.html'), /twin-link/);
});

test('checks route conflicts before any write or copy', (t) => {
  const { root, get, put, run } = project(t);
  const route = get('server/web.mjs').replace(
    'const files = new Map([',
    'const files = new Map([\n  ["/twin.css", ["other", "text/css"]],',
  );
  put('server/web.mjs', route);
  assert.notEqual(run().status, 0);
  assert.equal(get('server/web.mjs'), route);
  assert.throws(() => get('.local/twin/twin.mjs'), { code: 'ENOENT' });
  assert.doesNotMatch(get('web/index.html'), /twin-link/);
});
test('empty asset fails before template patch, unrelated edits are preserved', (t) => {
  const { get, put, run } = project(t);
  const index = get('web/index.html') + '<p>其他人的修改</p>';
  put('web/index.html', index);
  put('../dist/web/twin-data.json', '');
  assert.notEqual(run().status, 0);
  assert.equal(get('web/index.html'), index);
  put('../dist/web/twin-data.json', files['twin-data.json']);
  assert.equal(run().status, 0);
  assert.match(get('web/index.html'), /其他人的修改/);
});

test('only local requests with a pinned host and same origin can access scene data', async (t) => {
  const { root, run } = project(t);
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  const page = await loadRouter(root);
  const lan = {
    socket: { remoteAddress: '192.168.8.27' },
    headers: { 'x-forwarded-for': '192.168.8.9' },
  };
  for (const url of ['/twin', '/twin.css', '/twin.mjs', '/twin-data.json']) {
    for (const unsafe of [
      lan,
      { socket: { remoteAddress: undefined } },
      { headers: { host: undefined } },
      { headers: { host: 'localhost:8765' } },
      { headers: { host: '192.168.8.9:1234' } },
      { headers: { host: 'rebind.invalid:8765' } },
      { headers: { origin: 'null' } },
      { headers: { origin: 'http://rebind.invalid:8765' } },
      { headers: { 'sec-fetch-site': 'same-site' } },
      { headers: { 'sec-fetch-site': 'cross-site', 'sec-fetch-mode': 'cors' } },
    ]) {
      assert.equal(await page(url, unsafe), null, url + JSON.stringify(unsafe));
    }
    for (const site of ['same-origin', 'none', undefined]) {
      assert.equal(
        (await page(url, { headers: { origin: 'http://192.168.8.9:8765', 'sec-fetch-site': site } }))
          .code,
        200,
      );
    }
  }
  for (const url of ['/', '/connect']) {
    const { body, code } = await page(url, lan);
    assert.equal(code, 200);
    assert.doesNotMatch(body, /twin-link/);
    assert.match(body, /dog-state/);
  }
  assert.equal((await page('/style.css', lan)).code, 200);
});
test('external navigation can open only the local twin document', async (t) => {
  const { root, run } = project(t);
  assert.equal(run().status, 0);
  const page = await loadRouter(root);
  const headers = { 'sec-fetch-site': 'cross-site', 'sec-fetch-mode': 'navigate' };
  assert.equal((await page('/twin', { headers })).code, 200);
  assert.equal(await page('/twin', { headers, socket: { remoteAddress: '192.168.8.27' } }), null);
  assert.equal(await page('/twin', { headers: { ...headers, origin: 'http://other.invalid' } }), null);
  for (const url of ['/twin.css', '/twin.mjs', '/twin-data.json'])
    assert.equal(await page(url, { headers }), null);
});

test('first-time install on an unmodified router checks local access before file reads', async (t) => {
  const { root, run, put } = project(t);
  put(
    'server/web.mjs',
    `const files = new Map([
  ['/', ['web/index.html', 'text/html']],
  ['/style.css', ['web/style.css', 'text/css']],
])
export async function servePage(req,res) {
  const asset = files.get(req.url)
  if (!asset) return false
  let body = req.read(asset)
  if (!body) return false
  return true
}
`,
  );
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  const { servePage } = await import(pathToFileURL(join(root, 'server/web.mjs')));
  const request = {
    socket: { localAddress: '127.0.0.1', localPort: 8765, remoteAddress: '127.0.0.2' },
    url: '/twin-data.json',
    headers: { host: '127.0.0.1:8765' },
    read: () => assert.fail('remote access triggered read'),
  };
  assert.equal(await servePage(request), false);
  const local = {
    ...request,
    socket: { ...request.socket, remoteAddress: '127.0.0.1' },
    read: () => Buffer.from('{}'),
  };
  assert.equal(await servePage(local), true);
});
test('new controller layout keeps alert and action buttons separate from the twin link', async (t) => {
  const { root, run, get, put } = project(t);
  put(
    'web/index.html',
    '<section id="dog-live" hidden><p id="dog-alert" role="status"></p></section><button id="dog-stop"></button>',
  );
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  const page = await loadRouter(root);
  assert.match(
    (await page('/')).body,
    /<\/p><a id="twin-link" href="\/twin".*<\/a><\/section><button id="dog-stop"/,
  );
  assert.equal(get('.local/twin/index.html'), files['index.html']);
  assert.equal(run().status, 0);
});
