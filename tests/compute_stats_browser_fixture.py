"""Browser fixture for issue #88: the console on a temporary state directory, and a way to put usage records
into the signed-in account's workspace (nothing is run: no model, no simulation, no training).

Run from the repository root with ``NEUXMIND_MAIL_DEV_ECHO=1``:
``PYTHONPATH=.:tests python tests/compute_stats_browser_fixture.py [info.json]``, then
``node tests/compute_stats_browser.cjs info.json [screenshot dir]``.

``info.json``: ``url`` (the console) and ``control`` (loopback only). ``POST <control>/plant`` puts the first
batch of records into every opened workspace; ``POST <control>/more`` lets the running session report more
Tokens and end. Both answer with what was written.
"""
import json
import signal
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainos.httpd import FastBindHTTPServer  # noqa: E402
from brainos.server import Application, make_handler  # noqa: E402

EVIL = '<img src=x onerror="window.csXss=1">'


def session(key, **values):
    return {'id': 'agent-session-' + key, 'project_id': 'project-robot-home', 'mode': 'engineering', 'model': 'fixture-model-a',
            'billing': 'tokenfans', 'name': '会话 ' + key, 'status': 'completed', 'usage': {}, 'events': [], 'artifacts': [],
            'objective': '测试', 'max_tokens': None, 'max_minutes': None, 'pending_question': None, 'pending_approval': None,
            'pending_requests': [], 'created_at': '2026-11-28T02:00:00+00:00', 'updated_at': '2026-11-28T02:05:00+00:00', **values}


def batch():
    """Kind → records of the first batch."""
    return {
        'agent_sessions': [
            session('survey', mode='discovery', name='样机 · 本体调查', status='interrupted', created_at='2026-11-28T02:40:16+00:00',
                    usage={'totalTokens': 31192, 'inputTokens': 30940, 'cachedInputTokens': 3200, 'outputTokens': 252}),
            session('build', name='生成仿真环境 ' + EVIL, model='fixture-model-b', status='completed', created_at='2026-11-28T09:00:00+00:00',
                    usage={'totalTokens': 250000, 'inputTokens': 240000, 'outputTokens': 10000}),
            session('down', name='模型服务不可用的一次', status='failed', created_at='2026-11-28T12:41:15+00:00'),
        ],
        'run_records': [
            {'id': 'run-sim-1', 'operation_id': 'op-sim-1', 'robot_id': 'robot-none', 'kind': 'skill_run', 'state': 'final', 'run_status': 'succeeded',
             'target': 'patrol', 'started_at': 1795870225.2, 'ended_at': 1795870243.5, 'duration_s': 18.3, 'simulated': True,
             'followed_at': '2026-11-28T12:50:25+00:00'},
            {'id': 'run-sim-2', 'operation_id': 'op-sim-2', 'robot_id': 'robot-none', 'kind': 'onsite', 'state': 'final', 'run_status': 'failed',
             'target': 'eval-1', 'started_at': 1795870300.0, 'ended_at': 1795870407.1, 'duration_s': 107.1, 'simulated': True,
             'followed_at': '2026-11-28T12:51:40+00:00'},
            {'id': 'run-real-1', 'operation_id': 'op-real-1', 'robot_id': 'robot-none', 'kind': 'skill_run', 'state': 'final', 'run_status': 'succeeded',
             'target': 'patrol', 'started_at': 1795871030.8, 'ended_at': 1795871090.8, 'duration_s': 60.0, 'simulated': False,
             'followed_at': '2026-11-28T13:03:03+00:00'},
        ],
        'hub_models': [{'id': 'hubm-fixture', 'name': '抓取策略', 'category': 'motion_rl', 'summary': '', 'created_at': '2026-11-27T01:00:00+00:00'}],
        'hub_rounds': [{'id': 'hubr-fixture-1', 'model_id': 'hubm-fixture', 'number': 1, 'status': 'accepted', 'version_id': '', 'set_id': '',
                        'created_at': '2026-11-28T02:46:28+00:00', 'closed_at': '2026-11-28T13:23:28+00:00'}],
        'hub_versions': [{'id': 'hubv-fixture-1', 'model_id': 'hubm-fixture', 'label': '第 6 轮 · 第 108 次更新', 'files': [],
                          'origin': {'round': 6, 'update': 108, 'steps': 2048, 'device': 'GPU'}, 'created_at': '2026-11-28T13:20:00+00:00'}],
        'hub_evaluations': [{'id': 'hube-fixture-1', 'model_id': 'hubm-fixture', 'version_id': 'hubv-fixture-1', 'set_id': '', 'mode': 'run',
                             'status': 'done', 'passed': 2, 'total': 2, 'metrics': {},
                             'cases': [{'success': True, 'duration_s': 4.0, 'steps': 200}, {'success': True, 'duration_s': 4.5, 'steps': 210}],
                             'created_at': '2026-11-28T13:21:00+00:00', 'finished_at': '2026-11-28T13:21:10+00:00'}],
    }


def more():
    return {'agent_sessions': [session('live', name='正在运行的一次', status='completed', created_at='2026-11-28T13:40:00+00:00',
                                       usage={'totalTokens': 900000, 'inputTokens': 880000, 'outputTokens': 20000})]}


def control(app):
    def write(records):
        written = 0
        with app.lock:
            workspaces = list(app.workspaces.values())
        for workspace in workspaces:
            for kind, rows in records.items():
                for row in rows:
                    workspace.store.put(kind, dict(row))
                    written += 1
        return {'written': written, 'workspaces': len(workspaces)}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            records = {'/plant': batch, '/more': more}.get(self.path)
            body = json.dumps(write(records()) if records else {'error': 'unknown'}).encode()
            self.send_response(200 if records else 404)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = FastBindHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == '__main__':
    tmp = tempfile.TemporaryDirectory()
    app = Application(tmp.name + '/app')
    server = FastBindHTTPServer(('127.0.0.1', 0), make_handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    side = control(app)
    info = {'url': f'http://127.0.0.1:{server.server_address[1]}', 'control': f'http://127.0.0.1:{side.server_address[1]}'}
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(info))
    print(json.dumps(info), flush=True)
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    while not stop.is_set():
        time.sleep(0.2)
    for item in (side, server):
        item.shutdown()
        item.server_close()
    app.close()
    tmp.cleanup()
