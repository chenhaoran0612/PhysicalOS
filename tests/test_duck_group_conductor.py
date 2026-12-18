"""Issue #106: the conductor of a group show, against a stage that only keeps time.

The stage here is made up: an action lasts as long as the score allows for it (on a clock that runs
``SCALE`` times faster), and a test can make one fail, be refused, or take too long. No robot is involved.
"""
import threading
import time
import unittest

from brainos import duck_group_conductor as conducting
from brainos import duck_group_score as scores

SCALE = 40.0


class Stage:
    def __init__(self, scale=SCALE):
        self.scale, self.lock = scale, threading.Lock()
        self.started, self.stopped, self.busy = [], {}, {}
        self.fail, self.refuse, self.slow, self.unfit, self.broken, self.lost = {}, set(), {}, {}, {}, set()

    def check(self, robot_id, actions):
        return self.unfit.get(robot_id, '')

    def start(self, robot_id, action, request_id):
        with self.lock:
            nth = sum(1 for seen in self.started if seen[:2] == (robot_id, action))
            self.started.append((robot_id, action, request_id, time.monotonic()))
            if self.busy.get(robot_id, 0) > time.monotonic():
                raise AssertionError(f'{robot_id} was sent {action} while still acting')
            if (robot_id, action, nth) in self.refuse:
                raise conducting.StageError('设备拒绝运行：急停已锁存')
            if (robot_id, action, nth) in self.broken:
                raise self.broken[(robot_id, action, nth)]
            if (robot_id, action, nth) in self.lost:
                self.busy[robot_id] = time.monotonic() + scores.seconds(action) / self.scale
                raise conducting.StageError('运行结果未知', maybe_running=True)
            lasts = (scores.seconds(action) + self.slow.get((robot_id, action, nth), 0.0)) / self.scale
            self.busy[robot_id] = time.monotonic() + lasts
            return {'operation_id': 'op-' + request_id, 'ends': self.busy[robot_id], 'key': (robot_id, action, nth), 'began': time.monotonic()}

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
        return ''


def robots(count):
    return [f'duck-{number}' for number in range(1, count + 1)]


class Case(unittest.TestCase):
    def conductor(self, count=6, stage=None, **more):
        self.stage = stage or Stage()
        self.score = scores.build(count)
        options = {'time_scale': SCALE, 'countdown_s': 1.0, 'poll_s': 0.2, 'late_out_s': 20.0, **more}
        return conducting.Conductor(self.stage, self.score, robots(count), 'show-1', **options)

    def run_to_end(self, conductor, seconds=60):
        conductor.start()
        self.assertTrue(conductor.wait(seconds), conductor.view()['summary'])
        return conductor.view()

    def cues_of(self, view, robot):
        return [cue for cue in view['cues'] if cue['robot'] == robot]


class AWholeShow(Case):
    def test_every_cue_is_sent_once_in_order_and_on_time(self):
        view = self.run_to_end(self.conductor(10))
        self.assertEqual(view['state'], 'finished')
        self.assertEqual(view['summary']['succeeded'], len(self.score['cues']))
        self.assertEqual((view['summary']['failed'], view['summary']['skipped'], view['summary']['out']), (0, 0, []))
        sent = [(robot_id, action) for robot_id, action, _, _ in self.stage.started]
        for index, robot_id in enumerate(robots(10)):
            planned = [cue['action'] for cue in self.score['cues'] if cue['robot'] == index]
            self.assertEqual([action for who, action in sent if who == robot_id], planned)
        self.assertEqual(len({request for _, _, request, _ in self.stage.started}), len(self.stage.started))
        self.assertLess(view['summary']['latest_s'], 20.0)
        self.assertTrue(all(duck['state'] == 'done' and duck['posture'] == 'seated' for duck in view['ducks']))

    def test_nothing_is_sent_before_its_time(self):
        conductor = self.conductor(6)
        began = time.monotonic()
        view = self.run_to_end(conductor)
        zero = began + 1.0 / SCALE
        by_request = {request: at for _, _, request, at in self.stage.started}
        for cue in view['cues']:
            self.assertGreaterEqual(by_request[f'show-1-{cue["id"]}'] - zero, cue['at_s'] / SCALE - 0.005, cue)

    def test_the_silent_duck_sits_through_the_show_and_has_the_last_move(self):
        self.run_to_end(self.conductor(8))
        last_beat = {f'show-1-{cue["id"]}' for cue in self.score['cues'] if cue['section'] == 'last_beat'}
        first_of_silent = next(at for robot_id, _, _, at in self.stage.started if robot_id == 'duck-2')
        before = max(at for _, _, request, at in self.stage.started if request not in last_beat)
        self.assertGreater(first_of_silent, before)
        self.assertEqual(self.stage.started[-1][0], 'duck-2')


class BeforeTheShow(Case):
    def test_it_needs_exactly_the_ducks_of_the_score(self):
        score = scores.build(6)
        for given in (robots(5), robots(7), ['a'] * 6):
            with self.assertRaises(ValueError):
                conducting.Conductor(Stage(), score, given, 'x')

    def test_the_check_names_each_duck_that_cannot_take_part(self):
        stage = Stage()
        stage.unfit = {'duck-3': '没有装技能 wonderduck.sit_and_stand'}
        conductor = self.conductor(6, stage)
        self.assertEqual(conductor.check(), {'duck-3': '没有装技能 wonderduck.sit_and_stand'})
        self.assertEqual(stage.started, [])

    def test_a_show_starts_only_once(self):
        conductor = self.conductor(6)
        conductor.start()
        with self.assertRaises(ValueError):
            conductor.start()
        conductor.stop()
        conductor.wait(10)


class ADuckDropsOut(Case):
    def test_a_failed_action_takes_only_that_duck_out_and_it_is_asked_to_sit(self):
        stage = Stage()
        stage.fail[('duck-3', 'look_around', 1)] = '摔倒了：站立展示开始后第 3.2 秒'
        view = self.run_to_end(self.conductor(6, stage))
        self.assertEqual(view['state'], 'finished')
        self.assertEqual(view['summary']['out'], ['03'])
        mine = self.cues_of(view, 2)
        failed = [cue for cue in mine if cue['status'] == 'failed']
        self.assertEqual([(cue['action'], cue['error']) for cue in failed], [('look_around', '摔倒了：站立展示开始后第 3.2 秒')])
        self.assertTrue(all(cue['status'] == 'skipped' for cue in mine if cue['at_s'] > failed[0]['at_s'] and not cue.get('extra')))
        sat = [cue for cue in mine if cue.get('extra')]
        self.assertEqual([(cue['action'], cue['status']) for cue in sat], [('rest', 'succeeded')])
        others = [cue for cue in view['cues'] if cue['robot'] != 2]
        self.assertTrue(all(cue['status'] == 'succeeded' for cue in others))
        self.assertEqual(view['ducks'][2]['posture'], 'seated')

    def test_a_refused_cue_takes_the_duck_out(self):
        stage = Stage()
        stage.refuse.add(('duck-1', 'get_up', 0))
        view = self.run_to_end(self.conductor(6, stage))
        lead = view['ducks'][0]
        self.assertEqual((lead['state'], lead['reason']), ('out', '设备拒绝运行：急停已锁存'))
        self.assertEqual(view['summary']['out'], ['01'])

    def test_a_duck_that_falls_too_far_behind_is_out_and_sits_down(self):
        stage = Stage()
        stage.slow[('duck-4', 'get_up', 0)] = 60.0            # e.g. it cooled its servos first
        view = self.run_to_end(self.conductor(6, stage))
        duck = view['ducks'][3]
        self.assertEqual(duck['state'], 'out')
        self.assertIn('晚了', duck['reason'])
        self.assertEqual(duck['posture'], 'seated')
        self.assertEqual(len(view['summary']['out']), 1)

    def test_a_little_late_is_kept_with_the_cue_and_the_duck_stays_in(self):
        stage = Stage()
        stage.slow[('duck-4', 'get_up', 0)] = 6.0
        view = self.run_to_end(self.conductor(6, stage))
        self.assertEqual(view['summary']['out'], [])
        first_show = [cue for cue in self.cues_of(view, 3) if cue['action'] == 'look_around'][0]
        self.assertGreater(first_show['late_s'], 2.0)

    def test_a_failed_sit_down_is_tried_once_more_and_a_duck_not_seen_sitting_is_named(self):
        stage = Stage()
        stage.fail[('duck-5', 'rest', 0)] = '没有坐下'
        view = self.run_to_end(self.conductor(6, stage))
        again = [cue for cue in self.cues_of(view, 4) if cue.get('extra')]
        self.assertEqual([(cue['action'], cue['status']) for cue in again], [('rest', 'succeeded')])
        self.assertEqual((view['ducks'][4]['state'], view['summary']['look_at']), ('out', []))
        stage = Stage()
        stage.fail[('duck-5', 'rest', 0)] = stage.fail[('duck-5', 'rest', 1)] = '没有坐下'
        view = self.run_to_end(self.conductor(6, stage))
        self.assertEqual(view['summary']['look_at'], ['05'])
        self.assertIn('到现场看', view['ducks'][4]['standing_warning'])

    def test_a_stage_that_breaks_takes_only_that_duck_out_and_the_show_still_ends(self):
        for where in ('start', 'poll'):
            with self.subTest(where=where):
                stage = Stage()
                if where == 'start':
                    stage.broken[('duck-3', 'look_around', 0)] = KeyError('project_id')
                else:
                    real_poll = stage.poll

                    def poll(robot_id, handle, real_poll=real_poll):
                        if handle['key'] == ('duck-3', 'look_around', 0):
                            raise AttributeError('run is not a dict')
                        return real_poll(robot_id, handle)
                    stage.poll = poll
                view = self.run_to_end(self.conductor(6, stage))
                duck = view['ducks'][2]
                self.assertEqual((view['state'], duck['state'], view['summary']['out']), ('finished', 'out', ['03']))
                self.assertIn('出错', duck['reason'])
                self.assertIn('duck-3', stage.stopped)                 # it may have been acting: stopped first
                self.assertEqual(duck['posture'], 'seated')
                self.assertEqual(view['summary']['pending'], 0)
                self.assertEqual([c for c in view['cues'] if c['status'] in ('sent', 'running')], [])

    def test_an_action_whose_start_is_unknown_is_stopped_before_the_duck_is_asked_to_sit(self):
        stage = Stage()
        stage.lost.add(('duck-4', 'look_around', 0))
        view = self.run_to_end(self.conductor(6, stage))
        self.assertEqual(view['summary']['out'], ['04'])
        self.assertIn('duck-4', stage.stopped)
        rest = next(at for who, action, _, at in stage.started if who == 'duck-4' and action == 'rest')
        self.assertGreater(rest, stage.stopped['duck-4'])
        self.assertEqual(view['ducks'][3]['posture'], 'seated')

    def test_a_stop_that_was_not_confirmed_is_said(self):
        stage = Stage()
        stage.lost.add(('duck-4', 'look_around', 0))
        stage.stop = lambda robot_id: '设备未确认停止'
        view = self.run_to_end(self.conductor(6, stage))
        self.assertEqual(view['ducks'][3]['stop_error'], '设备未确认停止')


class Stopping(Case):
    def test_stop_ends_the_show_for_everybody(self):
        conductor = self.conductor(8)
        conductor.start()
        time.sleep((1.0 + 11.0) / SCALE)                       # the wings are up, the left is showing
        conductor.stop('有人走进了场地')
        self.assertTrue(conductor.wait(10))
        view = conductor.view()
        self.assertEqual((view['state'], view['stop_reason']), ('stopped', '有人走进了场地'))
        sent_after = len(self.stage.started)
        time.sleep(0.2)
        self.assertEqual(len(self.stage.started), sent_after)
        self.assertGreater(view['summary']['skipped'], 0)
        self.assertEqual(view['summary']['pending'], 0)
        self.assertTrue(self.stage.stopped)
        for duck in view['ducks']:
            self.assertEqual(duck['state'], 'stopped')
            self.assertEqual(duck['posture'], 'seated', duck)       # stopped in the middle or standing idle: all were sat down
        self.assertEqual(view['summary']['look_at'], [])

    def test_a_duck_standing_idle_at_the_stop_is_asked_to_sit(self):
        stage = Stage()
        conductor = self.conductor(6, stage, poll_s=0.05)
        conductor.start()
        time.sleep((1.0 + 2.0 + 4.8) / SCALE)                  # the left wing just got up, its next cue is not due
        conductor.stop()
        self.assertTrue(conductor.wait(10))
        view = conductor.view()
        sat = [cue for cue in view['cues'] if cue.get('extra')]
        self.assertTrue(sat, view['summary'])
        self.assertTrue(all(cue['action'] == 'rest' for cue in sat))

    def test_a_stop_during_the_countdown_sends_nothing(self):
        conductor = self.conductor(6, countdown_s=40.0)
        conductor.start()
        conductor.stop()
        self.assertTrue(conductor.wait(10))
        view = conductor.view()
        self.assertEqual((view['state'], self.stage.started, self.stage.stopped), ('stopped', [], {}))
        self.assertTrue(all(cue['status'] == 'skipped' for cue in view['cues']))

    def test_a_record_that_could_not_be_kept_is_said(self):
        def lost(conductor):
            raise OSError('disk full')
        conductor = self.conductor(6, on_end=lost)
        conductor.start()
        conductor.stop()
        conductor.wait(10)
        time.sleep(0.1)
        self.assertIn('disk full', conductor.view()['record_error'])

    def test_stopping_before_or_after_the_show_changes_nothing(self):
        conductor = self.conductor(6)
        self.assertEqual(conductor.stop()['state'], 'ready')
        view = self.run_to_end(conductor)
        self.assertEqual(conductor.stop()['state'], 'finished')
        self.assertEqual(view['summary']['skipped'], 0)


if __name__ == '__main__':
    unittest.main()
