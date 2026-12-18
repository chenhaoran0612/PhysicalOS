"""Issue #108: a task's multi-robot plan run from the application, through each robot's real management layer.

Every robot here is the real edge runtime behind its HTTP gateway with a made-up body (the one of
tests/test_duck_group.py): it "does" a skill by waiting as long as the action lasts, on a faster clock.
Two of the three are WonderDucks and the third reports another brand and model, so the line-up is mixed.
What is under test is the way from a task's plan to several management layers and back; no physics.
"""
import tempfile
import time
import unittest

from brainos import duck_group_score, duck_skills, robot_scope, task_group, task_group_plan
from brainos.errors import CodedError
from brainos.service import Platform
from test_duck_group import SCALE, SHOWS, runtime_support

ROBOTS = 3
OTHER = ('Acme Robotics', 'Walker W1')


def skill(action):
    return duck_group_score.skill_of(action)


def cue(lane, at_s, action, **more):
    return {'lane': lane, 'at_s': at_s, 'skill_id': skill(action), 'title': duck_group_score.ACTIONS[action][0],
            'duration_s': duck_group_score.seconds(action), **more}


class Stage(unittest.TestCase):
    def setUp(self):
        try:
            self.support, body = runtime_support()
        except Exception as exc:          # pragma: no cover - depends on the runtime being importable
            self.skipTest(f'runtime 不可用：{exc}')

        class Other(body):
            def manifest(self):
                return {**super().manifest(), 'vendor': OTHER[0], 'model': OTHER[1]}

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.platform = Platform(self.tmp.name + '/ws')
        self.addCleanup(self.platform.close)
        self.groups = self.platform.task_groups
        self.groups.time_scale, self.groups.late_out_s, self.groups.countdown_s = SCALE, 30.0, 1.0
        self.pid = self.platform.add_project({'name': '群舞', 'objective': 'several robots on one clock'})['id']
        robot_scope.ensure_home(self.platform.store)
        self.bodies, self.ids = [], []
        for number in range(1, ROBOTS + 1):
            adapter = (Other if number == ROBOTS else body)(number)
            runtime = self.support.EdgeRuntime(adapter, f'{self.tmp.name}/robot-{number}', sandbox='inprocess')
            server = self.support.GatewayServer(runtime, self.support.TOKEN, port=0).start()
            self.addCleanup(self.close_runtime, runtime, server)
            robot = self.platform.add_robot({'project_id': robot_scope.HOME, 'name': f'机器人 {number:02d}', 'family': 'biped',
                                             'endpoint': server.url, 'token': self.support.TOKEN})
            self.platform.connect_robot({'robot_id': robot['id']})
            robot = self.platform.store.get('robots', robot['id'])
            for action in ('get_up', 'look_around', 'rest'):
                self.assertEqual(duck_skills.install(robot, SHOWS[action]), '', action)
            self.bodies.append(adapter)
            self.ids.append(robot['id'])
        self.cues = [cue(0, 0, 'get_up'), cue(1, 0, 'get_up'), cue(2, 2, 'get_up'),
                     cue(0, 6, 'look_around'), cue(1, 6, 'rest'), cue(2, 8, 'look_around'),
                     cue(0, 16, 'rest'), cue(2, 18, 'rest')]

    @staticmethod
    def close_runtime(runtime, server):
        server.close()
        runtime.runner.stop_all('test teardown')
        runtime.supervisor.halt_motion('test teardown')
        runtime.close()

    def call(self, what, **more):
        return getattr(self.groups, what)({'project_id': self.pid, **more})

    def save(self, cues=None, robots=None):
        return self.call('save', robots=self.ids if robots is None else robots, cues=self.cues if cues is None else cues)

    def start(self, **more):
        return self.call('start', hardware_authorized=True, onsite_confirmed=True, **more)

    def ended(self, seconds=60):
        deadline, run = time.monotonic() + seconds, None
        while time.monotonic() < deadline:
            run = self.call('status')['run']
            if run['state'] in ('finished', 'stopped'):
                self.assertTrue(self.groups._current.kept.wait(10))      # ended and its record kept
                return run
            time.sleep(0.05)
        self.fail(f'the run did not end: {run and run["summary"]}')

    # ------------------------------------------------------------------
    def test_a_new_task_has_no_line_up_and_sees_the_robots_of_the_account(self):
        view = self.call('view')
        self.assertEqual((view['robots'], view['cues'], view['run'], view['duration_s']), ([], [], None, 0.0))
        self.assertEqual(sorted(robot['id'] for robot in view['account_robots']), sorted(self.ids))
        self.assertTrue(all(robot['connected'] for robot in view['account_robots']))

    def test_the_line_up_may_mix_brands_and_models_and_each_robot_offers_its_own_skills(self):
        view = self.save()
        self.assertEqual([robot['label'] for robot in view['robots']], ['01', '02', '03'])
        labels = [robot['product_label'] for robot in view['robots']]
        self.assertEqual((labels[0], labels[1]), (labels[1], labels[0]))
        self.assertEqual(labels[2], ' '.join(OTHER))
        self.assertNotEqual(labels[0], labels[2])
        self.assertEqual((len(view['cues']), view['duration_s']), (8, 27.0))
        skills = self.call('skills')['skills']
        for robot_id in self.ids:
            self.assertTrue(skills[robot_id]['available'], skills[robot_id])
            self.assertEqual({item['id'] for item in skills[robot_id]['items']}, {skill(a) for a in ('get_up', 'look_around', 'rest')})
        task = self.platform.project(self.pid)
        self.assertNotIn('robot_id', task)                      # the robot a task was created with is another matter

    def test_three_robots_run_the_whole_plan_through_their_management_layers(self):
        self.save()
        self.assertEqual(self.start()['run']['state'], 'running')
        run = self.ended()
        self.assertEqual((run['state'], run['summary']['succeeded'], run['summary']['failed'], run['summary']['skipped']),
                         ('finished', 8, 0, 0), run['summary'])
        self.assertEqual([[move.name for move in body.moves] for body in self.bodies],
                         [['get_up', 'look_around', 'rest'], ['get_up', 'rest'], ['get_up', 'look_around', 'rest']])
        operations = [op for op in self.platform.store.list('operations') if op['kind'] == 'skill_run']
        self.assertEqual(len(operations), 8)
        kept = self.platform.store.get(task_group.RUNS, run['id'])
        self.assertEqual((kept['project_id'], kept['state'], kept['summary']['succeeded']), (self.pid, 'finished', 8))
        events = [event for event in self.platform.store.list('events') if event['action'] == 'task.group_run']
        self.assertEqual(len(events), 1)
        self.assertEqual(self.call('view')['run']['id'], run['id'])
        self.assertEqual([entry['id'] for entry in self.call('history')['runs']], [run['id']])

    def test_a_robot_that_fails_is_out_and_the_others_finish(self):
        self.bodies[2].falls.add(('look_around', 1))
        self.save()
        self.start()
        run = self.ended()
        self.assertEqual((run['state'], run['summary']['out']), ('finished', ['03']))
        self.assertIn('摔倒了', run['robots'][2]['reason'])
        self.assertEqual([move.name for move in self.bodies[2].moves], ['get_up', 'look_around'])
        self.assertEqual([c['status'] for c in run['cues'] if c['lane'] != 2], ['succeeded'] * 5)

    def test_stop_stops_every_robot_and_nothing_more_is_sent(self):
        self.save()
        self.start()
        time.sleep((1.0 + 7.0) / SCALE)
        with self.assertRaisesRegex(ValueError, '正在运行'):
            self.save(cues=[])
        with self.assertRaisesRegex(ValueError, '已经有一次多机运行'):
            self.start()
        self.call('stop', reason='测试停止')
        run = self.ended(30)
        self.assertEqual((run['state'], run['stop_reason']), ('stopped', '测试停止'))
        self.assertGreater(run['summary']['skipped'], 0)
        sent = sum(len(body.moves) for body in self.bodies)
        time.sleep(0.5)
        self.assertEqual(sum(len(body.moves) for body in self.bodies), sent)
        self.assertTrue(all(body.stops for body in self.bodies[:1]))
        with self.assertRaisesRegex(ValueError, '没有多机运行'):
            self.call('stop')

    def test_nothing_starts_without_the_go_ahead_or_when_a_robot_cannot_take_part(self):
        with self.assertRaisesRegex(ValueError, '还没有动作'):
            self.start()
        self.save()
        with self.assertRaises(CodedError) as refused:
            self.call('start')
        self.assertEqual(refused.exception.code, 'authorization_required')
        with self.assertRaises(CodedError) as refused:
            self.call('start', hardware_authorized=True)             # these robots were not started by the console: they count as real
        self.assertEqual(refused.exception.code, 'onsite_confirmation_required')
        self.save(cues=self.cues + [cue(1, 20, 'flash_step')])
        with self.assertRaisesRegex(ValueError, r'02 号（机器人 02）：没有装这些技能：wonderduck\.flash_step'):
            self.start()
        self.assertEqual(sum(len(body.moves) for body in self.bodies), 0)
        self.assertEqual(self.platform.store.list(task_group.RUNS), [])

    def test_a_robot_deleted_from_the_account_is_shown_as_gone_and_blocks_the_run(self):
        self.save()
        self.platform.store.delete('robots', self.ids[1])
        view = self.call('view')
        self.assertEqual([bool(robot.get('gone')) for robot in view['robots']], [False, True, False])
        with self.assertRaisesRegex(ValueError, '02 号机器人已经不在账号里了'):
            self.start()
        kept = self.save(cues=[c for c in self.cues if c['lane'] != 1])        # it may stay in the line-up until taken out
        self.assertEqual(len(kept['cues']), 6)
        self.save(robots=[self.ids[0], self.ids[2]], cues=[cue(0, 0, 'get_up'), cue(1, 0, 'get_up')])
        with self.assertRaisesRegex(ValueError, '找不到所选的机器人'):
            self.save(robots=[self.ids[0], self.ids[1]], cues=[])

    def test_a_plan_is_checked_and_belongs_to_its_task(self):
        with self.assertRaisesRegex(ValueError, '一台机器人一次只能做一个动作'):
            self.save(cues=[cue(0, 0, 'look_around'), cue(0, 3, 'rest')])
        self.assertEqual(self.call('view')['cues'], [])
        self.save()
        other = self.platform.add_project({'name': '另一个任务', 'objective': 'nothing arranged'})['id']
        self.assertEqual(self.groups.view({'project_id': other})['cues'], [])
        for missing in (None, '', 'project-nope', robot_scope.HOME):
            with self.subTest(task=missing), self.assertRaisesRegex(ValueError, '这个任务已经不在了'):
                self.groups.view({'project_id': missing})

    def test_deleting_the_task_takes_its_plan_and_runs_along(self):
        self.save(cues=[cue(0, 0, 'get_up')])
        self.start()
        self.ended()
        self.platform.task_remove.remove({'project_id': self.pid})
        self.assertEqual(self.platform.store.list(task_group.KIND), [])
        self.assertEqual(self.platform.store.list(task_group.RUNS), [])
        self.assertEqual(len(self.platform.store.list('robots')), ROBOTS)

    def test_a_task_whose_run_is_under_way_is_not_deleted(self):
        self.save()
        self.start()
        with self.assertRaisesRegex(ValueError, '多机运行正在进行'):
            self.platform.task_remove.remove({'project_id': self.pid})
        self.assertIsNotNone(self.platform.project(self.pid))
        self.assertEqual(self.call('status')['run']['state'], 'running')
        self.call('stop')
        self.ended(30)
        self.platform.task_remove.remove({'project_id': self.pid})
        self.assertEqual(self.platform.store.list(task_group.RUNS), [])

    def test_a_task_cannot_go_while_its_run_is_ended_but_not_yet_kept(self):
        keep, entered, go = self.groups._keep, [], []

        def slow(ended, task_id):
            entered.append(1)
            deadline = time.monotonic() + 10
            while not go and time.monotonic() < deadline:
                time.sleep(0.01)
            keep(ended, task_id)

        self.groups._keep = slow
        self.save(cues=[cue(0, 0, 'get_up')])
        self.start()
        deadline = time.monotonic() + 30
        while not entered and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.call('status')['run']['state'], 'finished')      # every cue is done; the record is being written
        with self.assertRaisesRegex(ValueError, '多机运行正在进行'):
            self.platform.task_remove.remove({'project_id': self.pid})
        with self.assertRaisesRegex(ValueError, '已经有一次多机运行'):
            self.start()
        go.append(1)
        run = self.ended()
        self.assertEqual(self.platform.store.get(task_group.RUNS, run['id'])['state'], 'finished')
        self.platform.task_remove.remove({'project_id': self.pid})
        self.assertEqual(self.platform.store.list(task_group.RUNS), [])

    def test_a_duck_show_and_a_multi_robot_run_never_share_the_clock(self):
        shows = self.platform.group_shows
        show = {'robot_ids': self.ids * 2, 'hardware_authorized': True, 'onsite_confirmed': True}
        self.save()
        shows._starting = True                                   # a show (issue #106) is checking its ducks
        with self.assertRaisesRegex(ValueError, '小鸭群体演出正在进行'):
            self.start()
        shows._starting = False
        self.assertFalse(self.groups.active())
        self.assertEqual(sum(len(body.moves) for body in self.bodies), 0)
        self.start()
        with self.assertRaisesRegex(ValueError, '任务的多机运行正在进行'):
            shows.start(show)
        self.assertIsNone(shows.status({})['show'])
        self.call('stop')
        self.ended(30)

    def during_the_check(self, then):
        """Start a run and do ``then`` while its robots are being checked (the lock is not held then)."""
        check, done = task_group.PlanStage.check, []

        def checked(stage, robot_id, skill_ids):
            if not done:
                done.append(then())
            return check(stage, robot_id, skill_ids)

        task_group.PlanStage.check = checked
        self.addCleanup(setattr, task_group.PlanStage, 'check', check)
        return done

    def test_a_run_that_is_being_checked_does_not_start_once_the_application_exits(self):
        done = self.during_the_check(self.groups.close)
        self.save()
        with self.assertRaisesRegex(ValueError, '应用正在退出'):
            self.start()
        self.assertEqual(len(done), 1)
        self.assertEqual(sum(len(body.moves) for body in self.bodies), 0)
        self.assertEqual(self.platform.store.list(task_group.RUNS), [])
        with self.assertRaisesRegex(ValueError, '应用正在退出'):
            self.start()

    def test_the_plan_cannot_change_under_a_run_that_is_starting(self):
        def change():
            with self.assertRaisesRegex(ValueError, '正在运行'):
                self.save(cues=[cue(0, 0, 'rest')])
            with self.assertRaisesRegex(ValueError, '多机运行正在进行'):
                self.platform.task_remove.remove({'project_id': self.pid})
            other = self.platform.add_project({'name': '另一个任务', 'objective': 'its own plan'})['id']
            self.groups.save({'project_id': other, 'robots': self.ids[:1], 'cues': [cue(0, 0, 'rest')]})    # another task's plan may
            return True

        def show_too():
            with self.assertRaisesRegex(ValueError, '任务的多机运行正在进行'):      # nor does a duck show start meanwhile
                self.platform.group_shows.start({'robot_ids': self.ids * 2, 'hardware_authorized': True, 'onsite_confirmed': True})
            return change()

        done = self.during_the_check(show_too)
        self.save(cues=[cue(0, 0, 'get_up')])
        self.start()
        run = self.ended()
        self.assertEqual((done, run['summary']['succeeded']), ([True], 1))
        self.assertEqual([[move.name for move in body.moves] for body in self.bodies], [['get_up'], [], []])

    def test_a_robot_that_cannot_be_reached_or_is_not_connected_blocks_the_run(self):
        self.save()
        robot = self.platform.store.get('robots', self.ids[2])
        self.platform.store.put('robots', {**robot, 'endpoint': ''})
        with self.assertRaisesRegex(ValueError, '03 号（机器人 03）：没有接入管理层'):
            self.start()
        self.platform.store.put('robots', {**robot, 'endpoint': 'http://127.0.0.1:9'})
        with self.assertRaisesRegex(ValueError, '03 号（机器人 03）：连不上'):
            self.start()
        self.assertEqual(sum(len(body.moves) for body in self.bodies), 0)
        self.assertFalse(self.groups.active())

    def test_the_label_and_clock_helpers(self):
        self.assertEqual((task_group_plan.label(0), task_group_plan.label(11), task_group_plan.clock(75.4)), ('01', '12', '1:15'))


if __name__ == '__main__':
    unittest.main()
