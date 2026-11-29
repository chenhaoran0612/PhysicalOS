"""Browser fixture for issue #94: the console on a temporary state directory next to the real cloud
app of this checkout (``tests/cloud_fixture.py``: a local uvicorn on SQLite in a temporary directory).

Run from the repository root with ``NEUXMIND_MAIL_DEV_ECHO=1``:
``PYTHONPATH=spec:runtime:sdk:.:tests python tests/open_platform_browser_fixture.py [info.json]``, then
``node tests/open_platform_browser.cjs info.json [screenshot dir]``.

The browser test tells the control address (``info['control']``) what to do for the signed-in account:

* ``/cloud-login`` — a verified cloud account for the workspace, signed in;
* ``/plant`` — records of every kind that can be shared, with addresses and tokens in them that must not be;
* ``/call`` — a pretend robot keeps a link to the cloud and a third party places one call on it;
* ``/read?key=…&path=/open/…`` — what a third party gets from the cloud with that key.

Nothing leaves this computer; no robot and no model service is involved.
"""
import json
import os
import secrets
import signal
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# No cloud of this computer is ever asked: the default cloud address is a port nothing listens on.
if 'NEUXMIND_DEFAULT_CLOUD_URL' not in os.environ:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        os.environ['NEUXMIND_DEFAULT_CLOUD_URL'] = 'http://127.0.0.1:%d' % probe.getsockname()[1]
os.environ.setdefault('NEUXMIND_OPEN_SHARE_SECONDS', '2')         # the timer is seen working within the test

import cloud_fixture  # noqa: E402
from brainos.httpd import FastBindHTTPServer  # noqa: E402
from brainos.server import Application, make_handler  # noqa: E402
from test_open_platform import plant  # noqa: E402

SKILL = {'id': 'goto_place', 'version': '0.1.0', 'digest': 'ab' * 32, 'title': '去指定地点', 'description': '走到一个地点',
         'parameters': [{'name': 'place', 'type': 'str', 'required': True}], 'requires': ['system.health'], 'motion': False,
         'timeout_s': 600, 'remote': {'allowed': True, 'set_by': 'owner@example.test', 'set_at': time.time() - 100}}


def control(app, cloud):
    accounts = {}       # workspace → its cloud account

    def third_party_call(account):
        robot_key = cloud.call('POST', '/api-keys', {'name': '机器人', 'scopes': ['device:link']}, account)['key']
        caller = cloud.call('POST', '/api-keys', {'name': '调度系统', 'scopes': ['skills:invoke']}, account)['key']
        device = raw('POST', '/device-link/sync', robot_key, {
            'schema': 'neuxmind.device_link.v1',
            'device': {'instance_id': 'dog-1', 'name': 'Dog', 'family': 'quadruped', 'simulated': True, 'runtime_version': '0.5.0'},
            'state': {'estop_latched': False, 'busy': False, 'motion_blocked': False}, 'skills': [SKILL], 'calls': [], 'stops': []})[1]
        call = raw('POST', '/open/robots/%s/skills/goto_place/calls' % device['device_id'], caller,
                   {'request_id': 'order-' + secrets.token_hex(4), 'parameters': {'place': '会议室'}})[1]
        return {'device_id': device['device_id'], 'call_id': call['call']['id']}

    def raw(method, path, key, body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(cloud.url + '/api/v1' + path, data=data, method=method,
                                         headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=20) as response:
                return response.status, json.loads(response.read() or b'{}')
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b'{}')

    class Control(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            with app.lock:
                workspaces = list(app.workspaces.items())
            answer = {'workspaces': len(workspaces)}
            if url.path == '/read':
                status, body = raw('GET', query['path'][0], query['key'][0])
                answer = {'status': status, 'body': body}
            for name, workspace in workspaces:
                if url.path == '/cloud-login':
                    email = 'owner-%s@issue94.test' % secrets.token_hex(4)
                    accounts[name] = cloud.register(email)
                    workspace.cloud.configure({'base_url': cloud.url})
                    workspace.cloud.login({'email': email, 'password': cloud_fixture.PASSWORD})
                elif url.path == '/plant':
                    plant(workspace.store)
                elif url.path == '/call':
                    answer.update(third_party_call(accounts[name]))
            body = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Control


if __name__ == '__main__':
    tmp = tempfile.TemporaryDirectory()
    cloud = cloud_fixture.CloudServer(models=())
    app = Application(tmp.name + '/app')
    server = FastBindHTTPServer(('127.0.0.1', 0), make_handler(app))
    side = FastBindHTTPServer(('127.0.0.1', 0), control(app, cloud))
    for one in (server, side):
        one.daemon_threads = True
        threading.Thread(target=one.serve_forever, daemon=True).start()
    try:
        info = {'url': f'http://127.0.0.1:{server.server_port}', 'control': f'http://127.0.0.1:{side.server_port}', 'cloud': cloud.url}
        with open(sys.argv[1] if len(sys.argv) > 1 else '/tmp/neuxmind-open-platform-ui.json', 'w') as f:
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
        cloud.stop()
        tmp.cleanup()
