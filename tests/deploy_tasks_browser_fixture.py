"""Browser fixture for issue #87: the console on a temporary state directory, and a control port.

Run from the repository root with ``NEUXMIND_MAIL_DEV_ECHO=1``:
``PYTHONPATH=.:tests python tests/deploy_tasks_browser_fixture.py [info.json]``, then
``node tests/deploy_tasks_browser.cjs info.json [screenshot dir]``.

A release needs a real robot that passed an on-site test, which a browser test has not got. So the
browser test makes its tasks through the page, and ``GET <control>/plant?first=<task>&second=<task>``
writes the rest into that account's records as the platform would have kept them: a robot that is
not connected, two applications (one bound by the first task, one by no task), a release of each,
and the requests sent for them. Nothing reaches a machine: the robot has no address.
"""
import json
import signal
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainos.httpd import FastBindHTTPServer  # noqa: E402
from brainos.robot_scope import HOME  # noqa: E402
from brainos.server import Application, make_handler  # noqa: E402

PRODUCT = {'vendor': 'NeuxMind 验收', 'model': 'Q1'}


def records(first, second):
    """What the account has kept: (kind, record) in the order they were made."""
    robot = {'id': 'robot-fixture-1', 'project_id': HOME, 'name': '巡检狗', 'family': 'quadruped', 'status': 'unconnected', 'product': PRODUCT, 'capabilities': [],
             'created_at': '2026-11-20T08:00:00+00:00'}
    spare = {**robot, 'id': 'robot-fixture-2', 'name': '备用狗'}
    app = {'id': 'application-fixture-1', 'project_id': HOME, 'robot_id': robot['id'], 'name': '每日巡检', 'version': '1.0', 'product': PRODUCT,
           'steps': [], 'created_at': '2026-11-21T08:00:00+00:00'}
    other = {**app, 'id': 'application-fixture-2', 'name': '夜间巡逻', 'robot_id': spare['id'], 'created_at': '2026-11-21T09:00:00+00:00'}
    release = {'id': 'release-fixture-1', 'project_id': HOME, 'application_id': app['id'], 'application_name': app['name'], 'robot_id': robot['id'],
               'status': 'deployed', 'created_at': '2026-11-25T09:00:00+00:00'}
    stray = {**release, 'id': 'release-fixture-2', 'application_id': other['id'], 'application_name': other['name'], 'robot_id': spare['id'],
             'created_at': '2026-11-25T09:30:00+00:00'}

    def operation(key, kind, at, **more):
        return {'id': 'operation-fixture-' + key, 'project_id': HOME, 'kind': kind, 'robot_id': robot['id'], 'status': 'succeeded',
                'created_at': at, **more}

    return [
        ('robots', robot), ('robots', spare), ('applications', app), ('applications', other),
        ('task_applications', {'id': 'binding-fixture-1', 'project_id': first, 'application_id': app['id'], 'created_at': '2026-11-21T10:00:00+00:00'}),
        ('deployments', release), ('deployments', stray),
        ('operations', operation('start-1', 'start', '2026-11-25T10:00:00+00:00', release_id=release['id'], finished_at='2026-11-25T10:02:00+00:00')),
        ('operations', operation('stop-1', 'stop', '2026-11-25T10:05:00+00:00', release_id=release['id'])),
        ('operations', operation('start-2', 'start', '2026-11-26T10:00:00+00:00', release_id=release['id'], status='rejected', error='设备拒绝：急停已锁存')),
        ('operations', operation('install-1', 'skill_install', '2026-11-22T10:00:00+00:00', robot_id=spare['id'], skill_id='patrol_places', version='1.0.0')),
        ('operations', operation('start-3', 'start', '2026-11-25T11:00:00+00:00', robot_id=spare['id'], release_id=stray['id'])),
    ]


def control_handler(app):
    class Control(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            done = 0
            if url.path == '/plant':
                for platform in list(app.workspaces.values()):
                    for kind, record in records(query['first'], query['second']):
                        platform.store.put(kind, record)
                        done += 1
            body = json.dumps({'written': done}).encode()
            self.send_response(200 if done else 404)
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
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    control = ThreadingHTTPServer(('127.0.0.1', 0), control_handler(app))
    threading.Thread(target=control.serve_forever, daemon=True).start()
    try:
        info = {'url': f'http://127.0.0.1:{server.server_port}', 'control': f'http://127.0.0.1:{control.server_port}'}
        with open(sys.argv[1] if len(sys.argv) > 1 else '/tmp/neuxmind-deploy-tasks-ui.json', 'w') as f:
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
        control.shutdown()
        control.server_close()
        server.shutdown()
        server.server_close()
        app.close()
        tmp.cleanup()
