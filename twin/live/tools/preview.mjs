// Temporary, host-only viewer for an already running controller that predates /twin.
import { execFileSync } from 'node:child_process';
import { createServer } from 'node:http';
import { networkInterfaces, homedir } from 'node:os';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const host = '127.0.0.1:18765';
const project = join(homedir(), 'Documents', 'ChatGPT', 'PhysicalAPP');
const assets = new Map([
  ['/twin', ['index.html', 'text/html']],
  ['/twin.mjs', ['twin.mjs', 'text/javascript']],
  ['/twin-data.json', ['twin-data.json', 'application/json']],
  ['/twin.css', ['twin.css', 'text/css']],
]);
export function access(req) {
  const { headers: h, url } = req;
  if (req.method !== 'GET' || req.socket.remoteAddress !== '127.0.0.1' || h.host !== host) return false;
  if (h.origin && h.origin !== 'http://' + host) return false;
  if (url === '/twin' && h['sec-fetch-mode'] === 'navigate') return true;
  if (![undefined, 'same-origin', 'none'].includes(h['sec-fetch-site'])) return false;
  return assets.has(url) || url === '/twin-status';
}
const localAddresses = () =>
  Object.values(networkInterfaces())
    .flat()
    .filter((i) => i.family === 'IPv4')
    .map((i) => i.address);
export function backend(run = execFileSync, dir = project, locals = localAddresses()) {
  const read = (...args) =>
    run('/usr/sbin/lsof', ['-nP', '-a', ...args, '-Ffn'], {
      encoding: 'utf8',
      timeout: 2200,
      stdio: ['ignore', 'pipe', 'ignore'],
    });
  const listener = read('-iTCP:8765', '-sTCP:LISTEN', '-c', 'node');
  const [, pid, ip] = /^p(\d+)\nf\d+\nn([.\d]+):8765\s*$/.exec(listener) || [];
  if (
    !pid ||
    !locals.includes(ip) ||
    !read('-p', pid, '-d', 'cwd')
      .split('\n')
      .includes('n' + dir)
  )
    throw Error('未找到本机遥控器');
  return 'http://' + ip + ':8765';
}
export function reader(address, direct) {
  return async (path, options) => {
    if (options.method !== 'GET' || !['/v1/status', '/v1/connect'].includes(path))
      throw Error('只允许读取状态');
    const base = address();
    if (!localAddresses().includes(new URL(base).hostname)) throw Error('本机网络已切换');
    return direct(base + path, { ...options, method: 'GET', redirect: 'error' });
  };
}
const point = (p) => p && { x: p.x, y: p.y, yaw: p.yaw };
export function select(data) {
  const { mode, serverTime } = data;
  const { phase, action } = data.devices?.dog || {};
  const {
    online,
    aligned,
    at,
    position,
    radar,
    moving,
    location,
    posture,
    armPaused,
    manager,
    busy,
    stop,
    estop,
    powerOff,
    poseGap,
  } = data.fleet?.dog || {};
  return {
    mode,
    serverTime,
    devices: { dog: { phase, action } },
    fleet: {
      dog: {
        online,
        aligned,
        at,
        moving,
        location,
        posture,
        armPaused,
        manager,
        busy,
        stop,
        estop,
        powerOff,
        poseGap: !!poseGap,
        position: point(position),
        radar: radar && {
          position: point(radar.position),
          state: radar.state,
          ageMs: radar.ageMs,
          armOnly: radar.armOnly,
        },
      },
    },
  };
}
export function telemetry(createClient, clock = () => performance.now()) {
  let client,
    pending,
    last = -Infinity;
  async function get() {
    try {
      const wait = 660 - (clock() - last);
      if (wait > 0) await new Promise((done) => setTimeout(done, wait));
      last = clock();
      if (!client) client = await createClient();
      return select(await client.status());
    } catch (e) {
      client = null;
      throw e;
    }
  }
  return () => {
    if (pending) return pending;
    pending = get().finally(() => {
      pending = null;
    });
    return pending;
  };
}
const policy =
  "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; script-src 'self'; style-src 'self'; img-src data: 'self'; connect-src 'self'";
export function view(status, root = new URL('../dist/web/', import.meta.url)) {
  return async (req, res) => {
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('Content-Security-Policy', policy);
    res.setHeader('Referrer-Policy', 'no-referrer');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    if (!access(req)) return res.writeHead(404).end();
    try {
      if (req.url === '/twin-status') {
        const data = await status();
        return res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(data));
      }
      const [file, mime] = assets.get(req.url);
      const bytes = await readFile(new URL(file, root));
      const body =
        req.url === '/twin'
          ? bytes.toString().replace('<head>', '<head><meta name="preview" content="local">')
          : bytes;
      res.writeHead(200, { 'Content-Type': mime + '; charset=utf-8' }).end(body);
    } catch (error) {
      if (req.url !== '/twin-status') console.error('场景文件无法读取', error.code);
      res.writeHead(503).end();
    }
  };
}
async function main() {
  const { createClient } = await import(pathToFileURL(join(project, 'web/api.mjs')));
  let base,
    checked = -Infinity;
  globalThis.fetch = reader(() => {
    if (performance.now() - checked > 8000) {
      base = backend();
      checked = performance.now();
    }
    return base;
  }, globalThis.fetch);
  const app = createServer({ requestTimeout: 8000, headersTimeout: 5000 }, view(telemetry(createClient)));
  app.maxConnections = 24;
  app.listen(18765, '127.0.0.1', () => console.log('http://' + host + '/twin'));
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) await main();
