"""Browser fixture for issue #93: the console on a temporary state directory, with sessions that used Tokens.

Run from the repository root with ``NEUXMIND_MAIL_DEV_ECHO=1``:
``PYTHONPATH=spec:runtime:sdk:.:tests python tests/usage_billing_browser_fixture.py [info.json]``, then
``node tests/usage_billing_browser.cjs info.json [screenshot dir]``.

No session is run and TokenFans is never asked: the browser test tells the control address
(``info['control']``) what to put into the signed-in account's records —

* ``/sessions`` — three sessions that used Tokens and one that used none;
* ``/account?as=key`` / ``balance`` / ``off`` — what the TokenFans summary says (connected by key,
  connected with a balance, not connected).
"""
import json
import signal
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainos.httpd import FastBindHTTPServer  # noqa: E402
from brainos.server import Application, make_handler  # noqa: E402

USAGE = {'totalTokens': 31192, 'inputTokens': 30940, 'cachedInputTokens': 3200, 'cacheWriteInputTokens': 0,
         'outputTokens': 252, 'reasoningOutputTokens': 40}
ACCOUNTS = {
    'off': None,
    'key': {'connected': True, 'balance': None, 'balance_at': None, 'console_url': 'https://tokenfans.ai'},
    'balance': {'connected': True, 'balance': {'minor': 12345, 'currency': 'CNY'}, 'balance_at': '2026-11-27T09:11:42+00:00',
                'console_url': 'https://tokenfans.ai'},
}


def session(key, **values):
    return {'id': 'agent-session-' + key, 'mode': 'engineering', 'model': 'model-a', 'billing': 'tokenfans', 'name': '会话 ' + key,
            'status': 'completed', 'usage': {}, 'created_at': '2026-11-28T02:00:00+00:00', 'updated_at': '2026-11-28T02:05:00+00:00',
            'events': [], **values}


def plant_sessions(workspace):
    task = (workspace.store.list('projects') or [{}])[0].get('id')
    for record in (session('a', usage=USAGE, name='搭一个上楼的场景', status='interrupted', created_at='2026-11-28T02:40:16+00:00'),
                   session('b', usage={'totalTokens': 1000, 'inputTokens': 900, 'outputTokens': 100}, mode='discovery', name='示例机器人 · 本体调查',
                           created_at='2026-11-27T09:20:00+00:00'),
                   session('c', model='model-b', usage={'totalTokens': 50000, 'inputTokens': 49000, 'outputTokens': 1000}, mode='repair',
                           name='修复相机驱动', created_at='2026-11-28T06:00:00+00:00'),
                   session('d', model='model-b', status='failed', name='没有用量的会话', created_at='2026-11-28T07:00:00+00:00')):
        workspace.store.put('agent_sessions', {**record, 'project_id': task})


def control(app):
    class Control(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlparse(self.path)
            with app.lock:
                workspaces = list(app.workspaces.values())
            for workspace in workspaces:
                if url.path == '/sessions':
                    plant_sessions(workspace)
                elif url.path == '/account':
                    given = ACCOUNTS[parse_qs(url.query).get('as', ['off'])[0]]
                    real = type(workspace.model_compute).summary
                    workspace.model_compute.summary = (lambda given=given, real=real, mc=workspace.model_compute:
                                                       {**real(mc), **given} if given else real(mc))
            body = json.dumps({'workspaces': len(workspaces)}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Control


if __name__ == '__main__':
    tmp = tempfile.TemporaryDirectory()
    app = Application(tmp.name + '/app')
    server = FastBindHTTPServer(('127.0.0.1', 0), make_handler(app))
    side = FastBindHTTPServer(('127.0.0.1', 0), control(app))
    for one in (server, side):
        one.daemon_threads = True
        threading.Thread(target=one.serve_forever, daemon=True).start()
    try:
        info = {'url': f'http://127.0.0.1:{server.server_port}', 'control': f'http://127.0.0.1:{side.server_port}'}
        with open(sys.argv[1] if len(sys.argv) > 1 else '/tmp/neuxmind-usage-billing-ui.json', 'w') as f:
            json.dump(info, f)
        print(info['url'], flush=True)

        def terminate(_signum, _frame):
            raise KeyboardInterrupt           # stopped with SIGTERM: clean up as on Ctrl-C

        signal.signal(signal.SIGTERM, terminate)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for one in (server, side):
            one.shutdown()
            one.server_close()
        app.close()
        tmp.cleanup()
