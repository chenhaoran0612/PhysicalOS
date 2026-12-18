import { createHash, randomUUID } from 'node:crypto';
import {
  lstatSync,
  mkdirSync,
  readFileSync,
  writeFileSync,
  linkSync,
  renameSync,
  unlinkSync,
} from 'node:fs';
import { isAbsolute, join, dirname } from 'node:path';

const routes = `  ['/twin', ['.local/twin/index.html', 'text/html']],
  ['/twin.css', ['.local/twin/twin.css', 'text/css']],
  ['/twin.mjs', ['.local/twin/twin.mjs', 'text/javascript']],
  ['/twin-data.json', ['.local/twin/twin-data.json', 'application/json']],`;
const legacyReveal = `  // A process still using the old allowlist must not advertise the new route.
  if (req.url === '/' || req.url === '/connect') {
    body = body.toString('utf8').replace('id="twin-link" hidden', 'id="twin-link"')
  }`;
const link = '<a id="twin-link" hidden href="/twin" target="_blank" rel="noopener">查看现场孪生 ↗</a>';
const reveal = `  // A process still using the old allowlist must not advertise the new route.
  if (req.url === '/' || req.url === '/connect') {
    const link = '${link}'
    body = body.toString('utf8').replace(link, localTwinRequest(req) ? link.replace(' hidden', '') : '')
  }`;
const guard = `// The controller is shared on the LAN. Only its host may read the site imagery or map.
function localTwinRequest(req) {
  const {localAddress, localPort, remoteAddress} = req.socket
  if (!localAddress || !localPort || remoteAddress !== localAddress) return false
  const host = localAddress + ':' + localPort
  const {origin, 'sec-fetch-site':site, 'sec-fetch-mode':mode} = req.headers
  if (req.headers.host !== host || (origin !== undefined && origin !== 'http://' + host)) return false
  if (req.url === '/twin' && mode === 'navigate') return true
  return site === undefined || site === 'same-origin' || site === 'none'
}
`;
const gate = "  if (asset?.[0].startsWith('.local/twin/') && !localTwinRequest(req)) return false";
const styles = `#twin-link { display:inline-flex;align-items:center;min-height:38px;color:#075746;
  font-size:.89rem;font-weight:650;text-underline-offset:3px }
#twin-link:focus-visible { outline:2px solid #075746;outline-offset:2px;border-radius:3px }
.reviewing #twin-link { display:none }`;
const assets = ['index.html', 'twin.css', 'twin.mjs', 'twin-data.json'];
const manifest = '.installed-sha256';
const stat = (path) => lstatSync(path, { throwIfNoEntry: false });
function read(path) {
  if (!stat(path)?.isFile()) throw Error('缺少普通文件或路径为链接 ' + path);
  return readFileSync(path);
}
function patch(text, needle, replacement, marker) {
  if (text.includes(replacement) && text.split(marker).length === 2) return text;
  if (text.includes(marker) || text.split(needle).length !== 2)
    throw Error('模板与预期不一致，请核对 ' + needle);
  return text.replace(needle, () => replacement);
}

function router(text) {
  if (!text.includes(routes) && /['"]\/twin(?:\.css|\.mjs|-data\.json)?['"]/.test(text))
    throw Error('路由已存在');
  const map = 'const files = new Map([';
  const check = '  if (!body) return false';
  const updated = patch(text, map, map + '\n' + routes, "['/twin'");
  for (const route of routes.split('\n')) {
    const key = route.split(',')[0].trim();
    if (updated.split(key).length !== 2) throw Error('路由重复 ' + key);
  }
  const entry = 'export async function servePage(';
  const helper = patch(updated, entry, guard + '\n' + entry, 'function localTwinRequest(');
  const asset = '  const asset = files.get(req.url)';
  const restricted = patch(helper, asset, asset + '\n' + gate, "startsWith('.local/twin/')");
  const migrated = restricted.replace(check + '\n' + legacyReveal, () => check + '\n' + reveal);
  return patch(migrated, check, check + '\n' + reveal, 'id="twin-link" hidden');
}

function page(text) {
  const alert = '<p id="dog-alert" role="status"></p>';
  const dog = text.includes(alert) ? alert : '<p id="dog-state">L2U 机器狗</p>';
  return patch(text, dog, dog + link, 'id="twin-link"');
}

function css(text) {
  if (text.includes(styles) && text.split('#twin-link').length === 4) return text;
  if (text.includes('#twin-link') || !text.includes('[hidden]')) throw Error('样式表有冲突');
  return text + (text.endsWith('\n') ? '' : '\n') + styles + '\n';
}

function digest(entries) {
  return Buffer.from(
    entries
      .map(({ name, bytes }) => createHash('sha256').update(bytes).digest('hex') + '  ' + name + '\n')
      .join(''),
  );
}

function planAssets(target) {
  const exists = stat(target);
  if (exists && !exists.isDirectory()) throw Error('目标不是目录 ' + target);
  const files = assets.map((name) => ({ name, bytes: read(join('dist', 'web', name)) }));
  if (files.some((file) => !file.bytes.length)) throw Error('场景文件为空');
  const old = exists ? read(join(target, manifest)) : null;
  const installed = exists ? assets.map((name) => ({ name, bytes: read(join(target, name)) })) : [];
  if (old && !old.equals(digest(installed))) throw Error('已有场景文件被修改，停止覆盖');
  return [
    ...files.map(({ name, bytes }, index) => ({
      path: join(target, name),
      before: installed[index]?.bytes,
      bytes,
    })),
    { path: join(target, manifest), before: old, bytes: digest(files) },
  ];
}

function atomicWrite({ path, before, bytes }) {
  if (before?.equals(bytes)) return false;
  const temp = join(dirname(path), '.twin-' + randomUUID());
  writeFileSync(temp, bytes, { flag: 'wx', mode: before ? stat(path).mode & 0o777 : 0o644 });
  try {
    if (before) {
      if (!before.equals(read(path))) throw Error('文件在安装期间已变化，停止覆盖 ' + path);
      renameSync(temp, path);
    } else {
      linkSync(temp, path);
    }
    return true;
  } finally {
    if (stat(temp)) unlinkSync(temp);
  }
}

function install(root) {
  if (!root || !isAbsolute(root)) throw Error('用法  node tools/install.mjs /absolute/projectRoot');
  for (const folder of [root, join(root, 'web'), join(root, 'server')]) {
    if (!stat(folder)?.isDirectory()) throw Error('项目路径异常 ' + folder);
  }
  const patched = [
    ['web/style.css', css],
    ['web/index.html', page],
    ['server/web.mjs', router],
  ].map(([file, apply]) => {
    const path = join(root, file);
    const before = read(path);
    return { path, before, bytes: Buffer.from(apply(before.toString('utf8'))) };
  });
  const local = join(root, '.local');
  if (stat(local) && !stat(local).isDirectory()) throw Error('本机数据目录不安全');
  const target = join(root, '.local', 'twin');
  const tasks = [...planAssets(target), ...patched];
  if (!stat(local)) mkdirSync(local, { mode: 0o700 });
  if (!stat(target)) mkdirSync(target, { mode: 0o700 });
  for (const task of tasks) if (atomicWrite(task)) console.log('已更新', task.path);
  console.log('静态页面就绪，服务载入新路由后可打开 /twin。');
}

try {
  install(process.argv[2]);
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
