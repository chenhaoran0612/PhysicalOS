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
TASKS = {"nod": (25, ("低头", "抬头")), "fall": (10, ("站",)), "long": (1500, ("走",))}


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
