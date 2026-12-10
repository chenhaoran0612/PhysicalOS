"""Issue #106: a group show run from the application, through each duck's real management layer.

Every duck here is the real edge runtime behind its HTTP gateway with a made-up body: it declares the
WonderDuck's skill models and "does" one by waiting as long as the score allows for it, on a faster
clock. The skills are the real skill packages of the kit's table, installed through the runtime. What is
under test is the way from one clock to many management layers and back; no robot and no physics.
"""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from brainos import duck_group, duck_group_score, duck_skills, wonderduck_kit
from brainos.errors import CodedError
from brainos.service import Platform

SCALE = 10.0
DUCKS = 6


def runtime_support():
    path = Path(__file__).resolve().parents[1] / 'runtime' / 'tests'
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
    import _support
    from neuxmind_runtime.hal import ActionHandle, ActionStatus, RobotAdapter

    class Move(ActionHandle):
        def __init__(self, body, name):
            self.body, self.name, self.cancelled = body, name, False
            self.ends = time.monotonic() + duck_group_score.seconds(name) / SCALE

        def poll(self):
            if self.cancelled:
                return ActionStatus(state='cancelled', error='stopped')
            if time.monotonic() < self.ends:
                return ActionStatus(progress=0.5)
            if (self.name, self.body.count(self.name)) in self.body.falls:
                return ActionStatus(state='failed', error='摔倒了')
            return ActionStatus(state='succeeded', progress=1.0, result={'completed': True, 'name': self.name})

        def cancel(self):
            self.cancelled = True

    class Body(RobotAdapter):
        def __init__(self, number):
            self.number, self.moves, self.stops, self.falls, self.lock = number, [], 0, set(), threading.Lock()

        def count(self, name):
            with self.lock:
                return sum(1 for move in self.moves if move.name == name)

        def manifest(self):
            return {'schema': 'robot.adapter.v2', 'spec_version': '1.3', 'instance_id': f'stage-duck-{self.number}',
                    'name': f'Duck {self.number}', 'vendor': wonderduck_kit.VENDOR, 'model': wonderduck_kit.MODEL,
                    'family': 'humanoid', 'adapter_version': '0.1.0', 'simulated': True,
                    'capabilities': [{'id': 'safety.stop', 'params': {'hardware_estop': False}}, {'id': 'system.health'},
                                     {'id': 'policy.run', 'params': {'policies': sorted(duck_group_score.ACTIONS), 'max_duration_s': 60.0}}],
                    'model_runtimes': [], 'safety': {'hardware_estop': False}}

        def read(self, cap_id):
            return {'ok': True, 'mode': 'stand', 'errors': {}}

        def invoke(self, cap_id, args):
            self.stop()
            return {'stopped': True}

        def start_action(self, cap_id, args):
            move = Move(self, args['name'])
            with self.lock:
                self.moves.append(move)
            return move

        def stop(self):
            self.stops += 1
            with self.lock:
                for move in self.moves:
                    move.cancel()

    return _support, Body


SHOWS = {show['id']: show for show in wonderduck_kit.SHOWS + wonderduck_kit.ACTIONS}


class Stage(unittest.TestCase):
    def setUp(self):
        try:
            self.support, body = runtime_support()
        except Exception as exc:          # pragma: no cover - depends on the runtime being importable
            self.skipTest(f'runtime 不可用：{exc}')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.platform = Platform(self.tmp.name + '/ws')
        self.addCleanup(self.platform.close)
        self.platform.group_shows.time_scale = SCALE
        self.platform.group_shows.late_out_s = 30.0          # ten times faster: a stall of the test machine is not a duck falling behind
        self.pid = self.platform.add_project({'name': 'Show', 'objective': 'group show'})['id']
        self.bodies, self.ids = [], []
        for number in range(1, DUCKS + 1):
            adapter = body(number)
            runtime = self.support.EdgeRuntime(adapter, f'{self.tmp.name}/duck-{number}', sandbox='inprocess')
            server = self.support.GatewayServer(runtime, self.support.TOKEN, port=0).start()
            self.addCleanup(self.close_runtime, runtime, server)
            robot = self.platform.add_robot({'project_id': self.pid, 'name': f'小鸭 {number:02d}', 'family': 'biped',
                                             'endpoint': server.url, 'token': self.support.TOKEN})
            self.platform.connect_robot({'robot_id': robot['id']})
            robot = self.platform.store.get('robots', robot['id'])
            for action in duck_group_score.ACTIONS:
                self.assertEqual(duck_skills.install(robot, SHOWS[action]), '', action)
            self.bodies.append(adapter)
            self.ids.append(robot['id'])

    @staticmethod
    def close_runtime(runtime, server):
        server.close()
        runtime.runner.stop_all('test teardown')
        runtime.supervisor.halt_motion('test teardown')
        runtime.close()

    def start(self, **more):
        return self.platform.group_shows.start({'robot_ids': self.ids, 'hardware_authorized': True, 'onsite_confirmed': True, **more})

    def ended(self, seconds=150):
        deadline, show = time.monotonic() + seconds, None
        while time.monotonic() < deadline:
            show = self.platform.group_shows.status({})['show']
            if show['state'] in ('finished', 'stopped'):
                return show
            time.sleep(0.1)
        self.fail(f'the show did not end: {show and show["summary"]}')

    # ------------------------------------------------------------------
    def test_the_plan_lists_the_accounts_wonderducks_and_gives_the_sheet(self):
        plan = self.platform.group_shows.plan({})
        self.assertEqual([duck['id'] for duck in plan['ducks']], self.ids)
        self.assertEqual((plan['ready'], plan['enough'], plan['score']['robot_count']), (DUCKS, True, DUCKS))
        self.assertIn(f'{DUCKS} 只 WonderDuck', plan['sheet'])
        self.assertIsNone(plan['current'])

    def test_six_ducks_perform_the_whole_show_through_their_management_layers(self):
        self.assertEqual(self.start()['show']['state'], 'running')
        show = self.ended()
        score = duck_group_score.build(DUCKS)
        self.assertEqual(show['state'], 'finished')
        self.assertEqual((show['summary']['succeeded'], show['summary']['failed'], show['summary']['skipped']),
                         (len(score['cues']), 0, 0), show['summary'])
        for index, body in enumerate(self.bodies):
            planned = [cue['action'] for cue in score['cues'] if cue['robot'] == index]
            self.assertEqual([move.name for move in body.moves], planned)
        runs = [op for op in self.platform.store.list('operations') if op['kind'] == 'skill_run']
        self.assertEqual(len(runs), len(score['cues']))
        self.assertTrue(all(op.get('onsite_confirmed') is True for op in runs))
        kept = self.platform.store.get(duck_group.KIND, show['id'])
        self.assertEqual((kept['state'], kept['summary']['succeeded']), ('finished', len(score['cues'])))
        events = [event for event in self.platform.store.list('events') if event['action'] == 'duck.group_show']
        self.assertEqual(len(events), 1)

    def test_a_duck_that_falls_is_out_and_the_others_finish(self):
        self.bodies[2].falls.add(('look_around', 2))
        self.start()
        show = self.ended()
        self.assertEqual((show['state'], show['summary']['out']), ('finished', ['03']))
        self.assertEqual(show['ducks'][2]['reason'], 'policy.run 失败：摔倒了')
        self.assertEqual(self.bodies[2].moves[-1].name, 'rest')
        done_by_others = [cue for cue in show['cues'] if cue['robot'] != 2 and cue['status'] != 'succeeded']
        self.assertEqual(done_by_others, [])

    def test_stop_stops_every_duck_and_sends_nothing_more(self):
        self.start()
        time.sleep((5 + 11) / SCALE)
        self.platform.group_shows.stop({'reason': '测试停止'})
        show = self.ended(30)
        self.assertEqual((show['state'], show['stop_reason']), ('stopped', '测试停止'))
        sent = sum(len(body.moves) for body in self.bodies)
        time.sleep(0.5)
        self.assertEqual(sum(len(body.moves) for body in self.bodies), sent)
        self.assertLess(sent, 30)

    def test_real_ducks_need_the_on_site_confirmation_and_the_authorization(self):
        with self.assertRaises(CodedError) as refused:
            self.platform.group_shows.start({'robot_ids': self.ids, 'hardware_authorized': True})
        self.assertEqual(refused.exception.code, 'onsite_confirmation_required')
        with self.assertRaises(CodedError) as refused:
            self.platform.group_shows.start({'robot_ids': self.ids, 'onsite_confirmed': True})
        self.assertEqual(refused.exception.code, 'authorization_required')
        self.assertEqual(sum(len(body.moves) for body in self.bodies), 0)

    def test_a_duck_that_is_not_ready_keeps_the_show_from_starting(self):
        robot = self.platform.store.get('robots', self.ids[4])
        self.platform.store.put('robots', {**robot, 'endpoint': ''})
        with self.assertRaises(ValueError) as refused:
            self.start()
        self.assertIn('05 号（小鸭 05）：没有接入管理层', str(refused.exception))
        self.assertEqual(sum(len(body.moves) for body in self.bodies), 0)
        self.assertIsNone(self.platform.group_shows.status({})['show'])

    def test_only_one_show_at_a_time_and_fewer_than_six_is_no_show(self):
        self.start()
        with self.assertRaises(ValueError) as refused:
            self.start()
        self.assertIn('已经有一场', str(refused.exception))
        self.platform.group_shows.stop({})
        self.ended(30)
        with self.assertRaises(ValueError):
            self.platform.group_shows.start({'robot_ids': self.ids[:5], 'hardware_authorized': True, 'onsite_confirmed': True})


if __name__ == '__main__':
    unittest.main()
