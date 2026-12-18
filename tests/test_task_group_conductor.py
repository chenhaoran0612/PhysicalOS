"""Issue #108: a task's multi-robot plan and its conductor, against a stage that only keeps time.

The stage is made up: an action lasts as long as its cue allows (on a clock that runs ``SCALE`` times
faster), and a test can make one fail, be refused, or take too long. No robot is involved.
"""
import threading
import time
import unittest

from brainos import task_group_conductor as conducting
from brainos import task_group_plan as plans

SCALE = 40.0


def cue(lane, at_s, skill='wave', duration_s=4.0, **more):
    return {'lane': lane, 'at_s': at_s, 'skill_id': skill, 'duration_s': duration_s, **more}


def plan(robots=3, cues=None):
    cues = cues if cues is not None else [cue(lane, at) for lane in range(robots) for at in (0.0, 6.0, 12.0)]
    return {'robots': [f'robot-{number}' for number in range(1, robots + 1)], 'cues': cues}


class Stage:
    def __init__(self, scale=SCALE):
        self.scale, self.lock = scale, threading.Lock()
        self.started, self.stopped, self.busy = [], {}, {}
        self.stop_says, self.stop_breaks, self.start_takes, self.sending = {}, set(), 0.0, threading.Event()
        self.fail, self.refuse, self.slow, self.unfit, self.lost, self.asked = {}, set(), {}, {}, set(), {}

    def check(self, robot_id, skill_ids):
        self.asked[robot_id] = list(skill_ids)
        return self.unfit.get(robot_id, '')

    def start(self, robot_id, sent, request_id):
        self.sending.set()
        time.sleep(self.start_takes)
        with self.lock:
            key = (robot_id, sent['at_s'])
            self.started.append((robot_id, sent['skill_id'], sent['at_s'], request_id, time.monotonic(), sent['parameters']))
            if self.busy.get(robot_id, 0) > time.monotonic():
                raise AssertionError(f'{robot_id} was sent {sent["skill_id"]} while still acting')
            if key in self.refuse:
                raise conducting.StageError('设备拒绝运行：急停已锁存')
            if key in self.lost:
                self.busy[robot_id] = time.monotonic() + sent['duration_s'] / self.scale
                raise conducting.StageError('运行结果未知', maybe_running=True)
            lasts = (sent['duration_s'] + self.slow.get(key, 0.0)) / self.scale
            self.busy[robot_id] = time.monotonic() + lasts
            return {'operation_id': 'op-' + request_id, 'ends': self.busy[robot_id], 'key': key, 'began': time.monotonic()}

    def poll(self, robot_id, handle):
        if self.stopped.get(robot_id, 0) >= handle['began']:
            return {'done': True, 'ok': False, 'error': '被停止'}
        if time.monotonic() < handle['ends']:
            return {'done': False}
        problem = self.fail.get(handle['key'])
        return {'done': True, 'ok': not problem, 'error': problem or ''}

    def stop(self, robot_id):
        with self.lock:
            self.stopped[robot_id] = time.monotonic()
            self.busy[robot_id] = 0
        if robot_id in self.stop_breaks:
            raise OSError('网络断了')
        return self.stop_says.get(robot_id, '')


class Plan(unittest.TestCase):
    def test_a_plan_is_kept_in_the_order_of_the_clock_with_ids_and_defaults(self):
        kept = plans.clean({'robots': ['a', 'b'], 'cues': [cue(1, 5), {'lane': 0, 'at_s': 0, 'skill_id': ' sit '}]})
        self.assertEqual([(c['lane'], c['at_s'], c['skill_id']) for c in kept['cues']], [(0, 0.0, 'sit'), (1, 5.0, 'wave')])
        self.assertEqual(kept['cues'][0]['duration_s'], plans.DEFAULT_DURATION_S)
        self.assertEqual(kept['cues'][0]['parameters'], {})
        self.assertEqual(len({c['id'] for c in kept['cues']}), 2)
        self.assertEqual(plans.duration(kept), 10.0)
        self.assertEqual(plans.skills_used(kept, 1), ['wave'])
        self.assertEqual(plans.clean(kept), kept)

    def test_robots_of_different_kinds_each_take_their_own_skill(self):
        kept = plans.clean({'robots': ['dog', 'duck'], 'cues': [cue(0, 0, 'dog.patrol'), cue(1, 0, 'wonderduck.get_up')]})
        self.assertEqual([plans.skills_used(kept, lane) for lane in (0, 1)], [['dog.patrol'], ['wonderduck.get_up']])

    def test_one_robot_cannot_do_two_actions_at_once(self):
        with self.assertRaisesRegex(ValueError, '01 号在 0:00 开始的「起身」要做 4 秒.*0:03 的「wave」就开始了'):
            plans.clean(plan(1, [cue(0, 0, title='起身'), cue(0, 3)]))
        plans.clean(plan(2, [cue(0, 0), cue(1, 3), cue(0, 4)]))          # another robot may, and back to back is fine

    def test_what_a_plan_may_not_hold_is_said_in_words(self):
        for broken, said in [
            ({'robots': ['a', 'a'], 'cues': []}, '同一台机器人不能占两个编号'),
            ({'robots': [f'r{n}' for n in range(plans.MAX_ROBOTS + 1)], 'cues': []}, '最多编排'),
            (plan(1, [cue(1, 0)]), '不在阵容里'),
            (plan(1, [cue(0, -1)]), '开始时间要不小于 0'),
            (plan(1, [cue(0, 0, duration_s=0)]), '预计用时要大于 0'),
            (plan(1, [cue(0, 0, skill='')]), '技能要填写'),
            (plan(1, [cue(0, 0, parameters=[1])]), '参数须为 JSON 对象'),
            (plan(1, [cue(0, 0, id='x'), cue(0, 9, id='x')]), '标识重复'),
            (plan(1, [cue(0, True)]), '开始时间要填一个数'),
            (plan(1, [cue(0, 0, duration_s=0.004)]), '预计用时要大于 0'),      # what is kept is rounded first, then checked
            (plan(1, [cue(0, 10 ** 400)]), '开始时间要填一个数'),
            (plan(1, [cue(0, float('nan'))]), '开始时间要填一个数'),
        ]:
            with self.subTest(said=said), self.assertRaisesRegex(ValueError, said):
                plans.clean(broken)


class Conducting(unittest.TestCase):
    def conductor(self, stage, what=None, **more):
        made = conducting.Conductor(stage, what or plan(), 'run-1', time_scale=SCALE,
                                    **{'late_out_s': 30.0, 'countdown_s': 0.4, **more})
        self.addCleanup(lambda: made.state == 'running' and (made.stop(), made.wait(10)))
        return made

    def test_every_robot_gets_its_cues_once_and_never_early(self):
        stage = Stage()
        made = self.conductor(stage, plan(3, [cue(0, 0, 'a', parameters={'n': 1}), cue(1, 0, 'b'), cue(2, 2, 'c'), cue(0, 6, 'a'), cue(1, 6, 'b')]))
        self.assertEqual(made.check(), {})
        began = time.monotonic()
        made.start()
        self.assertTrue(made.wait(20))
        view = made.view()
        self.assertEqual((view['state'], view['summary']['succeeded'], view['summary']['failed']), ('finished', 5, 0))
        self.assertEqual(sorted((s[0], s[1], s[2]) for s in stage.started),
                         [('robot-1', 'a', 0.0), ('robot-1', 'a', 6.0), ('robot-2', 'b', 0.0), ('robot-2', 'b', 6.0), ('robot-3', 'c', 2.0)])
        self.assertEqual(len({s[3] for s in stage.started}), 5)                       # every cue has its own request id
        for robot_id, _skill, at_s, _request, sent_at, _parameters in stage.started:
            self.assertGreaterEqual(sent_at - began, (0.4 + at_s) / SCALE - 0.005, (robot_id, at_s))
        self.assertEqual({(s[0], s[2]): s[5] for s in stage.started},                  # each cue carries its own parameters
                         {('robot-1', 0.0): {'n': 1}, ('robot-1', 6.0): {}, ('robot-2', 0.0): {}, ('robot-2', 6.0): {}, ('robot-3', 2.0): {}})
        self.assertEqual([robot['state'] for robot in view['robots']], ['done', 'done', 'done'])
        self.assertEqual(stage.stopped, {})

    def test_a_robot_without_cues_is_left_alone(self):
        stage = Stage()
        made = self.conductor(stage, plan(3, [cue(0, 0), cue(2, 0)]))
        stage.unfit['robot-2'] = '没有连接'
        self.assertEqual(made.check(), {})
        self.assertNotIn('robot-2', stage.asked)
        made.start()
        self.assertTrue(made.wait(10))
        self.assertEqual([robot['state'] for robot in made.view()['robots']], ['done', 'idle', 'done'])

    def test_the_check_names_the_robot_that_cannot_take_part(self):
        stage = Stage()
        stage.unfit['robot-2'] = '急停已锁存'
        self.assertEqual(self.conductor(stage).check(), {'robot-2': '急停已锁存'})
        self.assertEqual(stage.asked['robot-1'], ['wave'])

    def test_a_robot_whose_action_fails_is_out_and_the_others_finish(self):
        stage = Stage()
        stage.fail[('robot-2', 6.0)] = '摔倒了'
        made = self.conductor(stage)
        made.start()
        self.assertTrue(made.wait(20))
        view = made.view()
        self.assertEqual((view['state'], view['summary']['out']), ('finished', ['02']))
        mine = [c for c in view['cues'] if c['lane'] == 1]
        self.assertEqual([(c['status'], c.get('error', '')) for c in mine], [('succeeded', ''), ('failed', '摔倒了'), ('skipped', '02 号已经退出')])
        self.assertTrue(all(c['status'] == 'succeeded' for c in view['cues'] if c['lane'] != 1))
        self.assertNotIn('robot-2', stage.stopped)          # its action ended by itself: nothing to stop

    def test_a_refused_cue_puts_the_robot_out_without_a_stop(self):
        stage = Stage()
        stage.refuse.add(('robot-1', 0.0))
        made = self.conductor(stage)
        made.start()
        self.assertTrue(made.wait(20))
        view = made.view()
        self.assertEqual((view['robots'][0]['state'], view['robots'][0]['reason']), ('out', '设备拒绝运行：急停已锁存'))
        self.assertEqual(stage.stopped, {})

    def test_a_cue_whose_answer_was_lost_gets_the_robot_stopped(self):
        stage = Stage()
        stage.lost.add(('robot-3', 6.0))
        made = self.conductor(stage)
        made.start()
        self.assertTrue(made.wait(20))
        self.assertEqual(made.view()['summary']['out'], ['03'])
        self.assertIn('robot-3', stage.stopped)

    def test_a_robot_that_runs_too_late_is_out(self):
        stage = Stage()
        stage.slow[('robot-1', 0.0)] = 9.0                   # ends at 13 s; its next cue was at 6 s
        made = self.conductor(stage, late_out_s=5.0)
        made.start()
        self.assertTrue(made.wait(20))
        view = made.view()
        self.assertEqual(view['summary']['out'], ['01'])
        self.assertIn('已经晚了', view['robots'][0]['reason'])
        self.assertEqual([c['status'] for c in view['cues'] if c['lane'] == 0], ['succeeded', 'skipped', 'skipped'])

    def test_a_little_late_is_kept_with_the_cue_and_the_run_goes_on(self):
        stage = Stage()
        stage.slow[('robot-1', 0.0)] = 4.0                   # ends at 8 s; its next cue was at 6 s
        made = self.conductor(stage)
        made.start()
        self.assertTrue(made.wait(20))
        view = made.view()
        self.assertEqual(view['summary']['succeeded'], 9)
        self.assertGreater(view['summary']['latest_s'], 1.0)

    def test_stop_stops_the_robots_in_action_and_sends_nothing_more(self):
        stage = Stage()
        made = self.conductor(stage)
        made.start()
        time.sleep((0.4 + 2.0) / SCALE)
        made.stop('测试停止')
        self.assertTrue(made.wait(10))
        view = made.view()
        self.assertEqual((view['state'], view['stop_reason']), ('stopped', '测试停止'))
        self.assertEqual(len(stage.started), 3)
        self.assertEqual(set(stage.stopped), {'robot-1', 'robot-2', 'robot-3'})
        self.assertEqual([robot['state'] for robot in view['robots']], ['stopped'] * 3)
        self.assertEqual(view['summary']['skipped'], 6)
        sent = len(stage.started)
        time.sleep(0.3)
        self.assertEqual(len(stage.started), sent)

    def test_a_stop_during_the_countdown_sends_nothing_at_all(self):
        stage = Stage()
        made = self.conductor(stage, countdown_s=20.0)
        made.start()
        made.stop('还没开始就停了')
        self.assertTrue(made.wait(10))
        time.sleep(0.2)
        view = made.view()
        self.assertEqual((view['state'], stage.started, stage.stopped), ('stopped', [], {}))
        self.assertEqual(view['summary']['skipped'], 9)

    def test_a_stop_while_a_cue_is_being_sent_still_stops_that_robot(self):
        stage = Stage()
        stage.start_takes = 0.3                       # the stop arrives while every first cue is on its way to its robot
        made = self.conductor(stage)
        made.start()
        self.assertTrue(stage.sending.wait(10))
        time.sleep(0.1)                               # all three first cues are due at the same moment
        made.stop()
        self.assertTrue(made.wait(10))
        self.assertEqual(len(stage.started), 3)
        self.assertEqual(set(stage.stopped), {'robot-1', 'robot-2', 'robot-3'})
        for robot_id, _skill, _at, _request, sent_at, _parameters in stage.started:
            self.assertGreaterEqual(stage.stopped[robot_id], sent_at, robot_id)       # the stop is sent after the cue, never before it
        time.sleep(0.3)
        self.assertEqual(len(stage.started), 3)

    def test_a_stop_that_a_robot_did_not_confirm_is_kept_with_that_robot(self):
        stage = Stage()
        stage.stop_says['robot-2'] = '没有确认停止'
        stage.stop_breaks.add('robot-3')
        made = self.conductor(stage)
        made.start()
        time.sleep((0.4 + 2.0) / SCALE)
        made.stop()
        self.assertTrue(made.wait(10))
        view = made.view()
        self.assertEqual(view['summary']['look_at'], ['02', '03'])
        self.assertNotIn('stop_error', view['robots'][0])
        self.assertEqual(view['robots'][1]['stop_error'], '没有确认停止')
        self.assertIn('网络断了', view['robots'][2]['stop_error'])

    def test_a_plan_without_cues_or_a_second_start_is_refused(self):
        with self.assertRaisesRegex(ValueError, '还没有动作'):
            conducting.Conductor(Stage(), plan(2, []), 'run-0')
        made = self.conductor(Stage())
        made.start()
        with self.assertRaisesRegex(ValueError, '已经开始过了'):
            made.start()

    def test_the_end_is_reported_once_and_a_failing_record_is_said(self):
        ended = []

        def keep(conductor):
            ended.append(conductor.view()['state'])
            raise RuntimeError('磁盘满了')

        made = self.conductor(Stage(), plan(1, [cue(0, 0, duration_s=1.0)]), on_end=keep)
        made.start()
        self.assertTrue(made.wait(10))
        time.sleep(0.05)
        self.assertTrue(made.kept.wait(5))
        self.assertEqual(ended, ['finished'])
        self.assertIn('磁盘满了', made.view()['record_error'])
        self.assertEqual(plans.clean(plan(1, [cue(0, -0.004)]))['cues'][0]['at_s'], 0.0)
        self.assertEqual(str(plans.clean(plan(1, [cue(0, -0.004)]))['cues'][0]['at_s']), '0.0')


if __name__ == '__main__':
    unittest.main()
