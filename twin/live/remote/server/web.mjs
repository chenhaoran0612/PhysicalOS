import { readFile } from 'node:fs/promises'
import { phoneQR } from './phone.mjs'

const files = new Map([
  ['/twin', ['.local/twin/index.html', 'text/html']],
  ['/twin.css', ['.local/twin/twin.css', 'text/css']],
  ['/twin.mjs', ['.local/twin/twin.mjs', 'text/javascript']],
  ['/twin-data.json', ['.local/twin/twin-data.json', 'application/json']],
  ['/', ['web/index.html', 'text/html']],
  ['/connect', ['web/index.html', 'text/html']],
  ['/style.css', ['web/style.css', 'text/css']],
  ['/control.mjs', ['server/control.mjs', 'text/javascript']],
  ['/fleet.css', ['web/fleet.css', 'text/css']],
  ...['app.mjs', 'api.mjs', 'model.mjs', 'fleet.mjs', 'parcel.mjs', 'hash.js'].map(file =>
    ['/' + file, ['web/' + file, 'text/javascript']]),
  ...['Brand', 'Ducks', 'Rover'].map(name =>
    ['/' + name + '.svg', ['App/Assets.xcassets/' + name + '.imageset/' + name + '.svg', 'image/svg+xml']])
])

const policy = [
  "default-src 'none'", "base-uri 'none'", "frame-ancestors 'none'", "form-action 'none'",
  "script-src 'self'", "style-src 'self'", "img-src 'self' data:", "connect-src 'self'"
].join('; ')

// The controller is shared on the LAN. Only its host may read the site imagery or map.
function localTwinRequest(req) {
  const {localAddress, localPort, remoteAddress} = req.socket
  if (!localAddress || !localPort || remoteAddress !== localAddress) return false
  const host = localAddress + ':' + localPort
  const {origin, 'sec-fetch-site':site, 'sec-fetch-mode':mode} = req.headers
  if (req.headers.host !== host || (origin !== undefined && origin !== 'http://' + host)) return false
  if (req.url === '/twin' && mode === 'navigate') return true
  return site === undefined || site === 'same-origin' || site === 'none'
}

export async function servePage(req, res, root = new URL('../', import.meta.url)) {
  const asset = files.get(req.url)
  if (asset?.[0].startsWith('.local/twin/') && !localTwinRequest(req)) return false
  if (!asset && req.url !== '/phone.svg') return false
  let body
  try {
    // Only the file names in the map can be read. QR contents must never use an untrusted Host header.
    body = asset
      ? await readFile(new URL(asset[0], root))
      : await phoneQR(req.socket.localAddress, req.socket.localPort)
  } catch (error) {
    if (error.code === 'ENOENT') return false
    throw error
  }
  if (!body) return false
  // A process still using the old allowlist must not advertise the new route.
  if (req.url === '/' || req.url === '/connect') {
    const link = '<a id="twin-link" hidden href="/twin" target="_blank" rel="noopener">查看现场孪生 ↗</a>'
    body = body.toString('utf8').replace(link, localTwinRequest(req) ? link.replace(' hidden', '') : '')
  }
  res.writeHead(200, {
    'Content-Type': (asset?.[1] ?? 'image/svg+xml') + '; charset=utf-8',
    'Cache-Control': 'no-store',
    'Content-Security-Policy': policy,
    'Referrer-Policy': 'no-referrer',
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'Cross-Origin-Resource-Policy': 'same-origin'
  }).end(body)
  return true
}
