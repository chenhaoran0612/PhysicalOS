"""Made-up skill-model packages of a second duck for the tests of issue #101. Nothing here is a real robot
or a trained skill: a box on a floor and a "runner" that counts control steps, behind the interface a real
WonderDuck package brings (``project/app_kit/runner.py``: ``ShowRun``)."""
import hashlib
import io
import json
import zipfile
from pathlib import Path

RUNNER = '''"""A made-up runner with the interface of a WonderDuck package's own."""
import mujoco

SCENE = """<mujoco><option timestep="0.005"/><worldbody><light pos="0 0 2"/>
<geom name="floor" type="plane" size="2 2 0.1"/>
<body name="trunk" pos="0 0 0.06"><freejoint name="trunk_base_freejoint"/><geom type="box" size="0.05 0.04 0.05" mass="0.8"/></body>
</worldbody></mujoco>"""
TASKS = {"nod": (25, ("低头", "抬头")), "fall": (10, ("站",)), "long": (1500, ("走",)),
         "wave": (12, ("抬手", "放下")), "sit": (8, ("坐下",))}


class ShowRun:
    def __init__(self, show, skill_onnx, root=None):
        self.show = show
        self.max_steps, self.phases = TASKS[show]
        self.model = mujoco.MjModel.from_xml_string(SCENE)
        self.data = mujoco.MjData(self.model)
        self.tick, self.stood, self.homed = 0, 0, 0

    def reset(self, seed):
        mujoco.mj_resetData(self.model, self.data)
        mujoco.mj_forward(self.model, self.data)
        self.tick, self.seed = 0, seed

    def step(self):
        mujoco.mj_step(self.model, self.data)
        self.tick += 1
        phase = self.phases[min(len(self.phases) - 1, self.tick * len(self.phases) // self.max_steps)]
        if self.show == "fall" and self.tick >= 4:
            return {"done": True, "success": False, "reason": "fell", "phase": phase, "tick": self.tick}
        done = self.tick >= self.max_steps
        return {"done": done, "success": True if done else None, "reason": "complete" if done else "", "phase": phase, "tick": self.tick}

    def stand_reset(self):
        mujoco.mj_resetData(self.model, self.data)
        mujoco.mj_forward(self.model, self.data)
        self.homed += 1

    def stand_step(self):
        mujoco.mj_step(self.model, self.data)
        self.stood += 1
'''


def episodes(seeds, steps=800):
    return {'episodes': [{'seed': seed, 'success': True, 'steps': steps + i, 'reason': 'complete', 'seconds': round((steps + i) * 0.02, 2)}
                         for i, seed in enumerate(seeds)]}


def package_bytes(task, mujoco_version, skill=b'made-up-onnx', more=None, claimed=None):
    """A made-up skill package as a zip. ``claimed``: the skill checksum ``show.json`` names (its own by default)."""
    fixed, independent = range(1_700_003_000, 1_700_003_010), range(42, 52)
    files = {
        'show.json': json.dumps({'schema': 'wonderduck.show.v1', 'id': task, 'title': f'节目 {task}', 'skill': f'project/skill/{task}.onnx',
                                 'skill_sha256': claimed or hashlib.sha256(skill).hexdigest(), 'mujoco': mujoco_version, 'project': 'project',
                                 'iteration': 4, 'run': 'run3'}).encode(),
        f'project/skill/{task}.onnx': skill, 'project/app_kit/__init__.py': b'', 'project/app_kit/runner.py': RUNNER.encode(),
        'replay.mp4': b'\x00\x00\x00\x18ftypmp42made-up-video',
        'evidence/model-identity.json': json.dumps({'checkpoint_sha256': hashlib.sha256(skill).hexdigest(), 'training_device': 'NVIDIA A100'}).encode(),
        'evidence/cpu/fixed-cpu.json': json.dumps(episodes(fixed)).encode(),
        'evidence/cpu/independent-cpu.json': json.dumps(episodes(independent)).encode(),
        'evidence/groups.json': json.dumps({'groups': [{'id': 'sweep-d3-v6.4-f0.4', 'name': '延迟 3 步 · 6.4 V · 摩擦 0.4', 'file': 'evidence/sweep/a.json'},
                                                       {'id': 'fixed', 'name': '冒名', 'file': 'evidence/sweep/a.json'},
                                                       {'id': 'outside', 'name': '包外', 'file': 'project/skill/x.json'}]}).encode(),
        'evidence/sweep/a.json': json.dumps(episodes(fixed, 810)).encode(),
        'evidence/summary.json': json.dumps({'facts': [['力矩峰值', '0.94 N·m'], ['坏的一行', 3]], 'real_robot': ['2026-12-02 真机：第 9.33 秒摔倒']}).encode(),
        **(more or {})}
    listing = ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name, data in sorted(files.items()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr('SHA256SUMS', listing)
    return out.getvalue()


def kit(base, tasks, mujoco_version, product, broken=(), title='节目'):
    """The second duck's packages inside the made-up kit ``base`` (``<base>/<KIT_SUBDIR>``); returns its SHOWS."""
    root = Path(base) / product.KIT_SUBDIR
    (root / 'shows').mkdir(parents=True)
    shows, listed = [], {}
    for task in tasks:
        data = package_bytes(task, mujoco_version, claimed='0' * 64 if task in broken else None)
        (root / 'shows' / f'{task}.zip').write_bytes(data)
        sha = hashlib.sha256(data).hexdigest()
        shows.append({'id': task, 'title': f'{title} {task}', 'status': 'delivered', 'summary': '测试用的节目。', 'package': f'{task}.zip', 'sha256': sha,
                      'origin': {'round': 3, 'update': 4, 'device': 'NVIDIA A100'}, 'acceptance': {'fixed': [10, 10], 'independent': [10, 10]},
                      'independent_from': 42, 'independent_seeds': list(range(42, 52)), 'seconds': [16.0, 16.2],
                      'hub': product.HUB, 'kit': product.PROFILE_ID, 'vendor': product.VENDOR, 'model': product.MODEL, 'skill_prefix': product.SKILL_PREFIX})
        listed[task] = {'package': f'{task}.zip', 'sha256': sha, 'size': len(data)}
    (root / 'kit.json').write_text(json.dumps({'schema': 'duck.kit.v1', 'built_at': '2026-12-02T00:00:00Z', 'shows': listed}), encoding='utf-8')
    (root / 'training.json').write_text(json.dumps({'generated_at': 1, 'trained_on': '训练在 A100 服务器上进行', 'tasks': [
        {'id': tasks[0], 'title': f'节目 {tasks[0]}', 'active': True, 'qualified': True, 'series': [[3, 4, 10, 10, None]], 'evaluations': 1}]}), encoding='utf-8')
    (root / 'curves.json').write_text(json.dumps(curves(tasks[0])), encoding='utf-8')
    return tuple(shows)


def curves(task):
    """Made-up training curves of one show: two runs, the delivered model from the second; with rows a reader must drop."""
    return {'schema': 'wonderduck.curves.v1', 'generated_at': 1_796_000_000, 'source': '训练服务器上每次训练的日志', 'shows': {
        task: {'delivered': {'run': 2, 'iteration': 4}, 'runs': [
            {'name': 'v1', 'label': 'v1', 'first': 0, 'last': 3, 'logged': 300,
             'points': [[0, 1.5, 20.0], [1, 2.5, 40.0], 'bad', [2, float('1e300'), 1.0], [3, 6.0, 80.0], [4, True, 1.0]]},
            {'name': 'v2', 'label': 'v2', 'first': 2, 'last': 5, 'logged': 400, 'points': [[2, 5.0, 70.0], [5, 9.0, 120.0]]},
            {'name': 'empty', 'label': 'empty', 'points': []}, 'not a run']},
        'unknown': {'runs': [{'points': [[0, 1.0, 1.0]]}]}}}


def actions(base, names, mujoco_version, product):
    """One made-up package the ready-made actions ``names`` share, inside the kit ``base``; returns the product's ACTIONS."""
    root = Path(base) / product.KIT_SUBDIR
    skill = b'made-up-standing-policy'
    files = {'show.json': json.dumps({'id': 'actions', 'tasks': list(names), 'skill': 'project/skill/standing.onnx',
                                      'skill_sha256': hashlib.sha256(skill).hexdigest(), 'mujoco': mujoco_version, 'project': 'project'}).encode(),
             'project/skill/standing.onnx': skill, 'project/app_kit/__init__.py': b'', 'project/app_kit/runner.py': RUNNER.encode()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr('SHA256SUMS', ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name, data in sorted(files.items())))
    data = out.getvalue()
    (root / 'shows' / 'actions.zip').write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    listed = json.loads((root / 'kit.json').read_text(encoding='utf-8'))
    listed['shows']['actions'] = {'package': 'actions.zip', 'sha256': sha, 'size': len(data)}
    (root / 'kit.json').write_text(json.dumps(listed), encoding='utf-8')
    return tuple({'id': name, 'title': f'动作 {name}', 'summary': '测试用的出厂动作。', 'status': 'delivered', 'action': True, 'bundle': 'actions',
                  'package': 'actions.zip', 'sha256': sha, 'hub': product.HUB, 'kit': product.PROFILE_ID, 'vendor': product.VENDOR,
                  'model': product.MODEL, 'skill_prefix': product.SKILL_PREFIX} for name in names)


def script(skills, acts):
    """A made-up show: ``skills`` = {name: trained}, ``acts`` = [[names]]; with an act of an unknown skill a reader drops."""
    return {'schema': 'wonderduck.script.v1', 'title': '演出', 'about': '起身，做完每一幕，坐下。', 'source': '测试',
            'open': ['sit', 'wave'], 'close': ['sit', 'ghost'],
            'acts': [{'number': i + 1, 'title': f'第 {i + 1} 幕', 'skills': names} for i, names in enumerate(acts)] + [{'number': 99, 'title': '没有', 'skills': ['ghost']}],
            'skills': {name: {'title': f'技能 {name}', 'about': '做一下。', 'seconds': 5, 'trained': trained, 'lines': ['嘎嘎', 7]} for name, trained in skills.items()}}


def step(skill, status='succeeded', seconds=5.0, **more):
    return {'skill': skill, 'title': f'技能 {skill}', 'status': status, 'seconds': seconds, 'max_tilt_deg': 12.5, 'moved_m': 0.1, 'turned_deg': 3.0,
            'fell_at_s': None, 'line': '嘎', 'parts': [{'name': '表演', 'seconds': seconds, 'max_tilt_deg': 12.5}, 'bad'], **more}


def real():
    """Made-up runs on the real robot: a show, a single skill that fell (with a trace), a refused check, a voice
    session; and rows a reader must drop."""
    def run(key, kind, at, status, steps, **more):
        return {'id': key, 'kind': kind, 'started_at': at, 'title': f'{kind} {key}', 'status': status, 'finished': status == 'succeeded',
                'fallen': False, 'blocked': '', 'battery_v': 7.8, 'hottest_servo_c': 44.0, 'duration_s': 30.0, 'steps': steps, 'samples': [], **more}
    return {'schema': 'wonderduck.real.v1', 'generated_at': 1_796_000_000, 'robot': {'serial': 'abc123'}, 'source': '真机上的记录', 'runs': [
        run('show_1', 'show', '2026-12-02T06:25:59+08:00', 'succeeded', [step('wave'), step('nod', seconds=17.0), step('sit')]),
        run('skill_1', 'skill', '2026-12-02T05:40:25+08:00', 'failed', [step('wave'), step('nod', 'failed', 9.3, fell_at_s=9.33), step('sit')], fallen=True,
            samples=[{'t': 0.0, 'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'tilt_deg': 1.0}, {'t': 1.0, 'x': 0.3, 'y': 0.4, 'yaw': 0.1}, {'t': 'x'}, 'bad']),
        run('check_1', 'check', '2026-12-01T23:12:09+08:00', 'blocked', [], blocked='电量不足：7.00 V'),
        run('voice_1', 'voice', '2026-12-01T04:44:41+08:00', 'succeeded', [{'skill': 'nod', 'title': '技能 nod', 'status': 'called', 'seconds': None, 'parts': []}]),
        run('show_1', 'show', '2026-12-02T07:00:00+08:00', 'succeeded', []),          # the same id again
        run('no_time', 'show', 'yesterday', 'succeeded', []), run('odd', 'dance', '2026-12-02T07:00:00+08:00', 'succeeded', []), 'not a run']}


def extras(base, product, skills, acts):
    """Put the made-up real runs and show next to the packages of the made-up kit ``base``."""
    root = Path(base) / product.KIT_SUBDIR
    (root / 'real.json').write_text(json.dumps(real()), encoding='utf-8')
    (root / 'script.json').write_text(json.dumps(script(skills, acts)), encoding='utf-8')
