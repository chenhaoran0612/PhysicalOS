"""Issue #107: the replay clip of the task display — the route and camera sums (``replay_path``), where a point
is in a picture (``mujoco_replay.project``), the clips kept per task (``task_display_clip``) and one clip drawn
for real by the child tool (skipped where the mujoco package is not installed)."""
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import mujoco_support as ms
from brainos import mujoco_replay, replay_path, task_display_clip

ROOT = Path(__file__).resolve().parents[1]
HAVE_MUJOCO = importlib.util.find_spec('mujoco') is not None
JPEG = b'\xff\xd8' + b'picture'


def there_and_back(count=20, reach=6.0):
    half = count // 2
    out = [{'t': float(i), 'x': reach * i / half, 'y': 0.0, 'yaw': 0.0} for i in range(half + 1)]
    return out + [{'t': float(half + 1 + i), 'x': reach * (half - 1 - i) / half, 'y': 0.0, 'yaw': math.pi} for i in range(half)]


class RouteTests(unittest.TestCase):
    def test_samples_without_a_position_are_left_out_and_the_rest_are_in_time_order(self):
        points = replay_path.track([{'t': 2, 'x': 1, 'y': 0, 'yaw': 0}, {'t': 1, 'x': 0, 'y': 0, 'yaw': 0},
                                    {'t': 3, 'battery': 80}, 'nonsense', {'t': 4, 'x': 'far', 'y': 0}])
        self.assertEqual([p[0] for p in points], [1.0, 2.0])

    def test_a_turn_past_half_a_circle_is_not_drawn_as_a_spin_the_other_way(self):
        points = replay_path.track([{'t': 0, 'x': 0, 'y': 0, 'yaw': 3.0}, {'t': 1, 'x': 1, 'y': 0, 'yaw': -3.0}])
        self.assertLess(abs(points[1][3] - points[0][3]), 1.0)

    def test_a_run_that_went_nowhere_or_kept_too_little_is_not_replayed(self):
        still = [{'t': float(i), 'x': 1.0, 'y': 1.0, 'yaw': 0.0} for i in range(30)]
        self.assertFalse(replay_path.usable(still))
        self.assertFalse(replay_path.usable(there_and_back()[:3]))
        self.assertFalse(replay_path.usable(None))
        self.assertIsNone(replay_path.plan(still))
        self.assertTrue(replay_path.usable(there_and_back()))

    def test_the_plan_has_one_pose_a_picture_and_says_how_much_faster_it_plays(self):
        plan = replay_path.plan(there_and_back(), seconds=4.0, fps=12)
        self.assertEqual(plan['frames'], 48)
        self.assertEqual(len(plan['poses']), 48)
        self.assertAlmostEqual(plan['speed'], plan['run_seconds'] / 4.0, places=2)
        self.assertLess(math.dist(plan['poses'][0][:2], plan['poses'][-1][:2]), 0.8)      # it came back
        self.assertGreater(max(p[0] for p in plan['poses']), 5.0)                           # and had been away
        self.assertGreaterEqual(len(plan['route']), 4)

    def test_a_very_long_clip_is_cut_to_the_most_pictures_a_clip_may_have(self):
        plan = replay_path.plan(there_and_back(), seconds=10000.0, fps=24)
        self.assertEqual(plan['frames'], replay_path.MAX_FRAMES)

    def test_the_clip_ends_on_the_camera_it_began_with_so_the_loop_has_no_jump(self):
        plan = replay_path.plan(there_and_back(), seconds=6.0, fps=12)
        cameras = replay_path.cameras(plan['poses'], (3.0, 0.0), 12.0, 0.4, 12)
        first, last = cameras[0], cameras[-1]
        self.assertAlmostEqual(first['azimuth'] % 360, last['azimuth'] % 360, delta=1.0)
        self.assertAlmostEqual(first['elevation'], last['elevation'], delta=0.5)
        self.assertAlmostEqual(first['distance'], last['distance'], delta=0.05)
        self.assertGreater(max(c['distance'] for c in cameras), 2 * first['distance'])     # it rose to see the whole place

    def test_no_two_pictures_next_to_each_other_differ_by_a_jump_of_the_camera(self):
        plan = replay_path.plan(there_and_back())                  # a clip of the usual length, the robot turning on the spot
        cameras = replay_path.cameras(plan['poses'], (3.0, 0.0), 12.0, 0.4, plan['fps'])
        for before, after in zip(cameras, cameras[1:]):
            turn = abs((after['azimuth'] - before['azimuth'] + 180.0) % 360.0 - 180.0)
            self.assertLess(turn, 8.0)
            self.assertLess(abs(after['distance'] - before['distance']), 0.6)

    def test_something_in_the_way_brings_a_close_camera_nearer_and_leaves_the_overview_alone(self):
        wanted, wide = [4.0] * 40 + [12.0] * 40, [0.0] * 40 + [1.0] * 40
        free = [4.0] * 15 + [1.5] * 10 + [4.0] * 15 + [2.0] * 40
        settled = replay_path.settle_distances(wanted, free, wide, 24)
        self.assertLess(min(settled[:40]), 2.5)
        self.assertEqual(settled[-1], 12.0)
        self.assertTrue(all(a <= b + 1e-9 for a, b in zip(settled, wanted)))


class PictureTests(unittest.TestCase):
    VIEW = [0.0, -5.0, 2.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]          # at (0,-5,2), looking along +y, z up

    def test_what_the_camera_looks_at_is_in_the_middle_of_the_picture(self):
        u, v = mujoco_replay.project(self.VIEW, 45.0, 16 / 9, (0.0, 3.0, 2.0))
        self.assertAlmostEqual(u, 0.5)
        self.assertAlmostEqual(v, 0.5)

    def test_right_is_right_and_up_is_up(self):
        u, v = mujoco_replay.project(self.VIEW, 45.0, 16 / 9, (1.0, 0.0, 3.0))
        self.assertGreater(u, 0.5)
        self.assertLess(v, 0.5)
        # The page's script (web/task_display_clip.js tdcProject) is checked against these same numbers.
        self.assertAlmostEqual(u, 0.6358, places=4)
        self.assertAlmostEqual(v, 0.2586, places=4)

    def test_what_is_behind_the_camera_is_nowhere_in_the_picture(self):
        self.assertIsNone(mujoco_replay.project(self.VIEW, 45.0, 16 / 9, (0.0, -9.0, 2.0)))


class Store:
    def __init__(self, root, **kinds):
        self.root, self.kinds = root, kinds

    def list(self, kind):
        return self.kinds.get(kind, [])

    def get(self, kind, key):
        self.asked = getattr(self, 'asked', []) + [(kind, key)]
        return next((item for item in self.kinds.get(kind, []) if item.get('id') == key), None)


class Platform:
    def __init__(self, root, **kinds):
        self.store = Store(root, **kinds)
        self.mujoco = type('Sim', (), {'assets_dir': Path(root) / 'sim-assets'})()


def child_script(folder, body):
    script = Path(folder) / 'child.py'
    script.write_text('import json, sys\nfrom pathlib import Path\nout = Path(sys.argv[2])\n' + body, encoding='utf-8')
    return lambda args: [sys.executable, str(script), *args[1:]]


GOOD_CHILD = '''
config = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
print('@nx ' + json.dumps({'done': 1, 'total': 2}), flush=True)
picture = bytes([255, 216]) + b'picture'
(out / 'frames.bin').write_bytes(picture * 2)
(out / 'clip.json').write_text(json.dumps({'version': 1, 'frames': [[0, len(picture)], [len(picture), len(picture)]], 'fps': 12,
    'size': config['size'], 'speed': 2.0, 'run_seconds': 20.0, 'renderer': 'test', 'fovy': 45.0, 'views': [[0] * 9, [0] * 9],
    'robot': [[0, 0, 0], [1, 0, 0]], 'robot_height': 0.4, 'route': [[0, 0], [1, 0]], 'places': [], 'samples_seen': len(config['samples'])}))
print('@nx ' + json.dumps({'ok': True, 'frames': 2}), flush=True)
'''
BAD_CHILD = "print('@nx ' + json.dumps({'ok': False, 'error': '模型读不出来'}), flush=True)\n"


class ClipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='nx-display-clip-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / 'model').mkdir()
        (self.tmp / 'model' / 'model.json').write_text('{}', encoding='utf-8')
        engine = mock.patch('brainos.mujoco_sim.engine_available', return_value=True)
        engine.start()
        self.addCleanup(engine.stop)

    def saved(self, **changes):
        return {'scene_id': 'scene-1', 'scene': {'floor': {'size': [6, 6]}}, 'model_dir': str(self.tmp / 'model'),
                'family': 'quadruped', 'built_at': '2026-12-01T00:00:00Z', **changes}

    def platform(self, runs=None, saved='default', task='task-1'):
        runs = [self.a_run('run-1')] if runs is None else runs
        envs = {} if saved is None else {'patrol': {'saved': self.saved() if saved == 'default' else saved}}
        return Platform(self.tmp, task_sims=[{'id': 'sim-1', 'project_id': task, 'active': 'patrol', 'envs': envs}],
                        run_record_data=runs, projects=[{'id': 'task-1'}])

    @staticmethod
    def a_run(run_id, simulated=True, samples=None, followed_at='2026-12-02T10:00:00Z'):
        return {'id': run_id, 'operation_id': 'op-' + run_id, 'simulated': simulated, 'followed_at': followed_at,
                'ended_at': followed_at, 'samples': there_and_back() if samples is None else samples}

    @staticmethod
    def snapshot(platform, task='task-1'):
        return {'task': {'id': task}, 'summaries': [{'id': r['id'], 'samples': len(r['samples']), 'followed_at': r['followed_at'], 'simulated': r['simulated']}
                                                    for r in platform.store.list('run_record_data')]}

    def wait(self, clips, platform, state):
        deadline = time.time() + 20
        while time.time() < deadline:
            answer = clips.view(self.snapshot(platform))
            if answer['state'] == state:
                return answer
            time.sleep(0.05)
        self.fail(f'the clip did not become {state}: {answer}')

    def test_a_task_without_a_saved_environment_or_without_a_route_says_what_is_missing(self):
        platform = self.platform(saved=None)
        self.assertEqual(task_display_clip.DisplayClips(platform).view(self.snapshot(platform)),
                         {'state': 'none', 'reason': task_display_clip.NO_SCENE})
        platform = self.platform(runs=[])
        self.assertEqual(task_display_clip.DisplayClips(platform).view(self.snapshot(platform))['reason'], task_display_clip.NO_ROUTE)
        platform = self.platform(saved=self.saved(model_dir=str(self.tmp / 'gone')))
        self.assertEqual(task_display_clip.DisplayClips(platform).view(self.snapshot(platform))['reason'], task_display_clip.NO_MODEL)

    def test_a_run_on_a_real_robot_is_never_drawn_in_the_simulated_place(self):
        platform = self.platform(runs=[self.a_run('real', simulated=False), self.a_run('odd', simulated=None)])
        self.assertEqual(task_display_clip.DisplayClips(platform).view(self.snapshot(platform))['reason'], task_display_clip.NO_ROUTE)

    def test_another_tasks_environment_is_not_used(self):
        platform = self.platform(task='task-2')
        self.assertEqual(task_display_clip.DisplayClips(platform).view(self.snapshot(platform))['reason'], task_display_clip.NO_SCENE)

    def test_the_newest_simulated_run_with_a_route_is_drawn_once_and_kept(self):
        runs = [self.a_run('old', followed_at='2026-12-01T10:00:00Z'), self.a_run('new'),
                self.a_run('newer-real', simulated=False, followed_at='2026-12-03T10:00:00Z'),
                self.a_run('newest-still', samples=[{'t': 0, 'x': 0, 'y': 0}] * 9, followed_at='2026-12-04T10:00:00Z')]
        platform = self.platform(runs=runs)
        clips = task_display_clip.DisplayClips(platform)
        with mock.patch('brainos.mujoco_sim.tool_command', child_script(self.tmp, GOOD_CHILD)):
            first = clips.view(self.snapshot(platform))
            self.assertEqual((first['state'], first['run_id']), ('rendering', 'new'))
            ready = self.wait(clips, platform, 'ready')
        self.assertEqual((ready['frames'], ready['fps'], ready['size'], ready['simulated']), (2, 12, list(task_display_clip.SIZE), True))
        self.assertEqual(ready['operation_id'], 'op-new')
        # Only records that can be the one are read whole: not the real robot's, and none older than the one found.
        self.assertEqual({key for _, key in platform.store.asked}, {'newest-still', 'new'})
        self.assertNotIn('samples', json.dumps(ready))
        with mock.patch('brainos.mujoco_sim.tool_command', side_effect=AssertionError('drawn a second time')):
            again = task_display_clip.DisplayClips(platform).view(self.snapshot(platform))       # also after a restart
            self.assertEqual(again['id'], ready['id'])
            self.assertEqual(clips.view(self.snapshot(platform), have=ready['id']),
                             {key: ready[key] for key in ('id', 'run_id', 'operation_id', 'scene_id', 'simulated')} | {'state': 'ready', 'same': True})
        folders = [p for p in clips.root.glob('*/*')]
        self.assertEqual([p.name for p in folders], [ready['id']])
        self.assertFalse((folders[0] / 'replay.json').exists())                # the run's samples are not kept twice

    def test_pictures_are_read_one_by_one_and_nothing_else_can_be_asked_for(self):
        platform = self.platform()
        clips = task_display_clip.DisplayClips(platform)
        with mock.patch('brainos.mujoco_sim.tool_command', child_script(self.tmp, GOOD_CHILD)):
            clips.view(self.snapshot(platform))
            clip_id = self.wait(clips, platform, 'ready')['id']
        self.assertEqual(clips.frame(clip_id, 0), JPEG)
        self.assertEqual(task_display_clip.DisplayClips(platform).frame(clip_id, 1), JPEG)
        for wrong in ((clip_id, 2), (clip_id, -1), (clip_id, None), (clip_id, '0'), ('../' + clip_id, 0), ('0' * 20, 0), (None, 0)):
            with self.subTest(wrong=wrong):
                self.assertIsNone(clips.frame(*wrong))

    def test_a_clip_whose_index_points_outside_a_picture_gives_nothing(self):
        platform = self.platform()
        clips = task_display_clip.DisplayClips(platform)
        with mock.patch('brainos.mujoco_sim.tool_command', child_script(self.tmp, GOOD_CHILD)):
            clips.view(self.snapshot(platform))
            clip_id = self.wait(clips, platform, 'ready')['id']
        folder = next(clips.root.glob('*/' + clip_id))
        clip = json.loads((folder / 'clip.json').read_text(encoding='utf-8'))
        for index in ([[3, 5], [0, 9]], [[0, 10 ** 9], [0, 9]], [[-1, 9], [0, 9]], [['0', 9], [0, 9]]):
            with self.subTest(index=index):
                (folder / 'clip.json').write_text(json.dumps({**clip, 'frames': index}), encoding='utf-8')
                self.assertIsNone(task_display_clip.DisplayClips(platform).frame(clip_id, 0))

    def test_a_clip_that_cannot_be_drawn_says_why_and_is_tried_again_only_when_asked(self):
        platform = self.platform()
        clips = task_display_clip.DisplayClips(platform)
        with mock.patch('brainos.mujoco_sim.tool_command', child_script(self.tmp, BAD_CHILD)):
            clips.view(self.snapshot(platform))
            failed = self.wait(clips, platform, 'failed')
        self.assertIn('模型读不出来', failed['error'])
        self.assertEqual([p for p in clips.root.glob('*/*')], [])              # nothing half-drawn is left
        with mock.patch('brainos.mujoco_sim.tool_command', side_effect=AssertionError('tried without being asked')):
            self.assertEqual(clips.view(self.snapshot(platform))['state'], 'failed')
        with mock.patch('brainos.mujoco_sim.tool_command', child_script(self.tmp, GOOD_CHILD)):
            clips.retry(failed['id'])
            self.wait(clips, platform, 'ready')

    def test_starting_the_app_clears_what_was_left_half_drawn_and_the_clips_of_deleted_tasks(self):
        platform = self.platform()
        root = self.tmp / task_display_clip.FOLDER
        mine, gone = root / task_display_clip._key('task-1'), root / task_display_clip._key('deleted-task')
        for folder in (mine / ('a' * 20), mine / ('b' * 20 + '.work'), gone / ('c' * 20)):
            folder.mkdir(parents=True)
        (root / 'notes.txt').write_text('not a clip', encoding='utf-8')
        (root / 'other').mkdir()
        task_display_clip.DisplayClips(platform)
        self.assertEqual(sorted(p.name for p in mine.iterdir()), ['a' * 20])
        self.assertFalse(gone.exists())
        self.assertTrue((root / 'notes.txt').exists() and (root / 'other').exists())       # nothing it did not make

    def test_a_clip_finishing_does_not_remove_another_one_still_being_drawn(self):
        platform = self.platform()
        clips = task_display_clip.DisplayClips(platform)
        other = clips.root / task_display_clip._key('task-1') / ('d' * 20 + '.work')
        other.mkdir(parents=True)
        with mock.patch('brainos.mujoco_sim.tool_command', child_script(self.tmp, GOOD_CHILD)):
            clips.view(self.snapshot(platform))
            self.wait(clips, platform, 'ready')
        self.assertTrue(other.is_dir())

    def test_a_new_run_replaces_the_tasks_clip(self):
        platform = self.platform()
        clips = task_display_clip.DisplayClips(platform)
        with mock.patch('brainos.mujoco_sim.tool_command', child_script(self.tmp, GOOD_CHILD)):
            clips.view(self.snapshot(platform))
            first = self.wait(clips, platform, 'ready')['id']
            platform.store.kinds['run_record_data'].append(self.a_run('later', followed_at='2026-12-05T10:00:00Z'))
            clips.view(self.snapshot(platform))
            second = self.wait(clips, platform, 'ready')
        self.assertNotEqual(second['id'], first)
        self.assertEqual(second['run_id'], 'later')
        self.assertEqual([p.name for p in clips.root.glob('*/*')], [second['id']])
        self.assertIsNone(clips.frame(first, 0))


@unittest.skipUnless(HAVE_MUJOCO, 'needs the mujoco package')
class DrawnTests(unittest.TestCase):
    def test_the_child_tool_draws_a_run_as_pictures_with_their_cameras(self):
        from brainos import mujoco_model, mujoco_scene, runtime_bridge
        tmp = Path(tempfile.mkdtemp(prefix='nx-display-drawn-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / 'robot.urdf').write_bytes(ms.dog_urdf())
        mujoco_model.prepare(tmp / 'robot.urdf', 'urdf', tmp / 'model')
        samples = [{'t': float(i), 'x': -2.0 + 0.25 * min(i, 16 - i), 'y': -1.0, 'yaw': 0.0 if i < 8 else math.pi} for i in range(17)]
        (tmp / 'replay.json').write_text(json.dumps({
            'model_dir': str(tmp / 'model'), 'scene': mujoco_scene.validate(ms.scene()), 'family': 'quadruped',
            'samples': samples, 'size': [90, 160], 'seconds': 1.0, 'fps': 8}), encoding='utf-8')
        out = tmp / 'clip'
        out.mkdir()
        done = subprocess.run([sys.executable, '-m', 'brainos.mujoco_tool', 'replay', str(tmp / 'replay.json'), str(out)],
                              env={**runtime_bridge.child_env(), 'PYTHONPATH': os.pathsep.join(sys.path)}, cwd=str(ROOT),
                              capture_output=True, text=True, timeout=240)
        answers = [json.loads(line[4:]) for line in done.stdout.splitlines() if line.startswith('@nx ')]
        last = answers[-1] if answers else {}
        if last.get('ok') is not True and '渲染' in str(last.get('error')):
            self.skipTest('no renderer on this computer: ' + str(last.get('error')))
        self.assertEqual(last.get('ok'), True, done.stdout[-600:] + done.stderr[-600:])
        clip = json.loads((out / 'clip.json').read_text(encoding='utf-8'))
        self.assertEqual((len(clip['frames']), clip['fps'], clip['size']), (8, 8, [90, 160]))
        self.assertEqual((len(clip['views']), len(clip['robot'])), (8, 8))
        self.assertEqual({place['name'] for place in clip['places']}, {'门口', '墙后'})
        frames = (out / 'frames.bin').read_bytes()
        self.assertEqual(sum(size for _, size in clip['frames']), len(frames))
        for offset, size in clip['frames']:
            self.assertEqual(frames[offset:offset + 2], b'\xff\xd8')
        # The robot is in the picture where the page will mark it.
        for view, pose in zip(clip['views'], clip['robot']):
            at = mujoco_replay.project(view, clip['fovy'], 160 / 90, (pose[0], pose[1], clip['robot_height']))
            self.assertIsNotNone(at)
            self.assertTrue(-0.2 < at[0] < 1.2 and -0.2 < at[1] < 1.2, at)


if __name__ == '__main__':
    unittest.main()
