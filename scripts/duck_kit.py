#!/usr/bin/env python3
"""Build the Microduck kit the app is packaged with (issue #63, docs/DUCK_SKILLS.md).

    python scripts/duck_kit.py collect --from ~/code/duck-rl     # copy the delivered packages out of the training project
    python scripts/duck_kit.py build [--out .build/duck-kit] [--offline]

None of the kit is in this repository: the robot's meshes are the vendor's files and third-party models
under a non-commercial licence, and the weights are the training project's. They are kept in a folder on
the build computer (``--private``, else ``$NEUXMIND_PRIVATE_DUCK``, else ``~/code/PhysicalOS-private/duck``)::

    shows/<package file name>      the packages named in brainos/duck_kit.py SHOWS
    recordings/<file name>         the recordings of every accepted episode (duck_kit.RECORDINGS, issue #79)
    training.json                  the training progress when the packages were collected

``collect`` fills that folder from a checkout of the training project and, when the project's dashboard is
running on this computer, takes a copy of the training progress. Since issue #79 the packages come out of
the delivery bundle (duck_kit.BUNDLE, ``reports/training/models/``), a package of an older delivery from
its own folder. A bundle or package whose checksum is not the one in ``duck_kit.py`` is not copied; the
script prints the checksum it found, so that the list can be updated on purpose.

``build`` makes ``<out>/``: the packages under ``shows/<id>.zip`` (checksum checked again), the recordings
as ``recordings.zip`` (likewise), the physics
engine the packages were accepted on (MuJoCo 3.10.0, and onnxruntime for the two third-party gait
policies) unpacked from their wheels into ``engine/``, ``training.json``, ``NOTICE.txt`` and ``kit.json``.
The wheels are downloaded once into ``.build/duck-kit-wheels`` (``--offline`` uses only what is there).
Without the private folder the kit is left empty and the app lists the duck as not available.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brainos import duck_evidence, duck_kit, duck_real, duck_voice, wonderduck_kit  # noqa: E402

PRIVATE_ENV = 'NEUXMIND_PRIVATE_DUCK'
DEFAULT_PRIVATE = Path.home() / 'code' / 'PhysicalOS-private' / 'duck'
WHEELS = {'mujoco': duck_kit.ENGINE['mujoco'], 'onnxruntime': duck_kit.ENGINE['onnxruntime'], 'typing_extensions': '4.12.2'}
# Where the delivery is in the training project (relative to its root); a package that is not in the bundle
# is looked for in its show's own folder there.
DELIVERY = 'reports/training/models'
SOURCES = {
    'bow_roll': 'reports/training/models/bow_roll', 'water': 'reports/training/models/water',
    'penalty': 'reports/training/models/penalty',
    'drunk_circle': 'reports/training/evidence-circle-control',
}
# Parts of the wheels the engine never loads (viewers, tests, headers, model converters).
PRUNE = ('mujoco/MuJoCo_(mjpython).app', 'mujoco/testdata', 'mujoco/include', 'mujoco/introspect', 'mujoco/usd', 'mujoco/sysid',
         'mujoco/viewer.py', 'mujoco/mjpython', 'mujoco/experimental', 'onnxruntime/transformers', 'onnxruntime/tools', 'onnxruntime/quantization',
         'onnxruntime/datasets')
NOTICE = """Microduck AD-P102 kit (AgentOS for Physical Agent, issue #63)

This folder is not part of the app's own source. It holds, unchanged:

shows/*.zip
  The skill model packages of the duck-rl training project. Each package carries its own licence files
  and source records (vendor/SOURCES.md, vendor/*/LICENSE, vendor/*/SOURCE.md). In short:
  - Robot meshes "AD-P102 second version": the supplier's 3D print files. Not public; not to be passed on.
  - Nine placeholder meshes (battery, servos, electronics, bearings) and the robot description they come
    with: Pollen Robotics microduck_rl. Software Apache-2.0; the 3D models are Creative Commons
    Attribution-NonCommercial-ShareAlike (CC BY-NC-SA). They may not be used commercially.
  - HD1910 servo adaptation: Microduck-kissqy (parameters and training code Apache-2.0; its own
    documents and tools under a personal non-commercial licence) and fanhao375/microduck-replica (Apache-2.0).
  - BAM actuator model: see vendor/bam/LICENSE in each package.
  - velstand.onnx, roulade.onnx: Pollen Robotics microduck-policies, Apache-2.0.
  - The show policies (*.pt), choreography and judges: the duck-rl training project.

recordings.zip
  A video and a record of every accepted episode of the models in shows/ (the duck-rl training project's
  "120 场原速录像与索引"). The videos show the same robot meshes as the packages: the same terms apply.

engine/
  MuJoCo {mujoco} (Apache-2.0, Google DeepMind), onnxruntime {onnxruntime} (MIT, Microsoft),
  typing_extensions (PSF-2.0), from their wheels on pypi.org, with viewers, tests and headers removed.

Because of the non-commercial models, an installer that contains this kit is for internal use and
demonstration, not for sale.
"""


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def say(*parts):
    print(*parts, file=sys.stderr, flush=True)


def private_dir(named):
    return Path(named or os.environ.get(PRIVATE_ENV) or DEFAULT_PRIVATE)


def _bundle_members(path):
    """The packages in the delivery bundle by file name, when the bundle is the registered one."""
    if not path.is_file():
        say(f'  没有找到交付包：{path}')
        return None
    found = sha256(path)
    if found != duck_kit.BUNDLE['sha256']:
        say(f'  交付包已经换了（{found}），登记的是 {duck_kit.BUNDLE["sha256"]}；没有从里面复制')
        return None
    archive = zipfile.ZipFile(path)
    folder = duck_kit.BUNDLE['folder']
    return archive, {duck_evidence.member_name(i)[len(folder):]: i for i in archive.infolist()
                     if duck_evidence.member_name(i).startswith(folder) and not i.is_dir()}


def _collect_show(show, source, bundle, private):
    """Copy one show's package into the private folder; ``True`` when it is there with the registered checksum."""
    target = private / 'shows' / show['package']
    part = target.with_name(target.name + '.part')
    if bundle and show['package'] in bundle[1]:
        with bundle[0].open(bundle[1][show['package']]) as stream, open(part, 'wb') as out:
            shutil.copyfileobj(stream, out, 1 << 20)
    else:
        path = source / SOURCES.get(show['id'], f'{DELIVERY}/{show["id"]}') / show['package']
        if not path.is_file():
            say(f'  没有找到 {show["id"]}：{path}')
            return False
        shutil.copyfile(path, part)
    found = sha256(part)
    if found != show['sha256']:
        part.unlink()
        say(f'  {show["id"]}：训练项目里的包已经换了（{found}），登记的是 {show["sha256"]}；没有复制')
        return False
    os.replace(part, target)
    say(f'  已复制 {show["id"]}  {target.stat().st_size} 字节')
    return True


def _collect_recordings(source, private):
    path = source / DELIVERY / duck_kit.RECORDINGS['file']
    if not path.is_file():
        say(f'  没有找到录像包：{path}')
        return False
    found = sha256(path)
    if found != duck_kit.RECORDINGS['sha256']:
        say(f'  录像包已经换了（{found}），登记的是 {duck_kit.RECORDINGS["sha256"]}；没有复制')
        return False
    (private / 'recordings').mkdir(parents=True, exist_ok=True)
    target = private / 'recordings' / duck_kit.RECORDINGS['file']
    shutil.copyfile(path, target.with_name(target.name + '.part'))
    os.replace(target.with_name(target.name + '.part'), target)
    say(f'  已复制录像包  {target.stat().st_size} 字节')
    return True


def collect(args):
    source, private = Path(args.source).expanduser(), private_dir(args.private)
    (private / 'shows').mkdir(parents=True, exist_ok=True)
    bundle = _bundle_members(source / DELIVERY / duck_kit.BUNDLE['file'])
    try:
        problems = sum(not _collect_show(show, source, bundle, private) for show in duck_kit.PACKAGED)
    finally:
        if bundle:
            bundle[0].close()
    problems += not _collect_recordings(source, private)
    url = duck_kit.dashboard_url()
    training = duck_kit.fetch_training(url) if url and not args.no_training else None
    if training:
        training['collected_at'] = time.time()
        (private / 'training.json').write_text(json.dumps(training, ensure_ascii=False), encoding='utf-8')
        say(f'  已保存训练进展（{len(training["tasks"])} 个节目）')
    else:
        say('  训练看板没有应答，训练进展没有更新')
    if args.wonderduck:                             # issue #101
        problems += collect_wonderduck(Path(args.wonderduck).expanduser(), wonderduck_private(args.wonderduck_private, private))
    return 1 if problems else 0


# ---------------------------------------------------------------- issue #101: the WonderDuck's packages
WONDERDUCK_PRIVATE_ENV = 'NEUXMIND_PRIVATE_WONDERDUCK'
WONDERDUCK_DELIVERY = 'app_kit/_out/packages'           # in its training project: what app_kit/pack.py writes
WONDERDUCK_NOTICE = """WonderDuck skill models (AgentOS for Physical Agent, issue #101)

This folder is not part of the app's own source. It holds, unchanged, the skill-model packages of the
Hiwonder WonderDuck: per show one ONNX skill (the file the robot's own program loads), the judge it was
accepted by, a slimmed copy of the vendor's MuJoCo model of the robot (collision shapes as convex hulls,
display meshes with merged vertices), the vendor's fitted servo calibration and standing policy, the
records of training and acceptance, and one replay video.

The robot model, the calibration and the standing policy are the vendor's files (Hiwonder, from the
robot's training project). They are for use inside this installation: internal use and demonstrations,
not for redistribution.

The packages run on the physics engine in ../engine (the versions they were accepted on).
"""


# Issue #101: what the kit brings besides the packages: the recorded runs on the real robot, the fixed show.
WONDERDUCK_EXTRA = ((duck_real.REAL_FILE, '真机运行记录'), (duck_real.SCRIPT_FILE, '演出流程'))
WONDERDUCK_NARRATION = 'narration'                       # issue #104: in its training project, the line each skill says


def wonderduck_packages():
    """One entry per package file: every skill model, and the one package the ready-made actions share."""
    seen, out = set(), []
    for show in tuple(wonderduck_kit.PACKAGED) + tuple(getattr(wonderduck_kit, 'ACTIONS', ())):
        if show['package'] not in seen:
            seen.add(show['package'])
            out.append(show)
    return out


def wonderduck_private(named, duck_private):
    return Path(named or os.environ.get(WONDERDUCK_PRIVATE_ENV) or duck_private.parent / 'wonderduck')


def collect_wonderduck(source, private):
    """Copy the WonderDuck's packages and training records from its training project into the private folder."""
    (private / 'shows').mkdir(parents=True, exist_ok=True)
    problems = 0
    for show in wonderduck_packages():
        path, target = source / WONDERDUCK_DELIVERY / show['package'], private / 'shows' / show['package']
        if not path.is_file():
            say(f'  没有找到 WonderDuck 的 {show["id"]}：{path}')
            problems += 1
            continue
        found = sha256(path)
        if found != show['sha256']:
            say(f'  WonderDuck 的 {show["id"]}：训练项目里的包已经换了（{found}），登记的是 {show["sha256"]}；没有复制')
            problems += 1
            continue
        part = target.with_name(target.name + '.part')
        shutil.copyfile(path, part)
        os.replace(part, target)
        say(f'  已复制 WonderDuck {show["id"]}  {target.stat().st_size} 字节')
    training = source / WONDERDUCK_DELIVERY / 'training.json'
    if training.is_file() and duck_kit.MAX_SNAPSHOT_BYTES >= training.stat().st_size:
        shutil.copyfile(training, private / 'training.json')
        say('  已保存 WonderDuck 的训练记录')
    else:
        say('  没有找到 WonderDuck 的训练记录')
    curves = source / WONDERDUCK_DELIVERY / duck_kit.CURVES_FILE
    if curves.is_file() and duck_kit.MAX_CURVES_BYTES >= curves.stat().st_size:
        shutil.copyfile(curves, private / duck_kit.CURVES_FILE)
        say('  已保存 WonderDuck 的训练曲线')
    else:
        say('  没有找到 WonderDuck 的训练曲线')
    for name, what in WONDERDUCK_EXTRA:
        extra = source / WONDERDUCK_DELIVERY / name
        if extra.is_file() and duck_real.MAX_BYTES >= extra.stat().st_size:
            shutil.copyfile(extra, private / name)
            say(f'  已保存 WonderDuck 的{what}')
        else:
            say(f'  没有找到 WonderDuck 的{what}')
    return problems + collect_wonderduck_voice(source, private)


def collect_wonderduck_voice(source, private):
    """Issue #104: the line each skill says as it starts (``narration/`` of the training project), packed as one file."""
    folder = source / WONDERDUCK_NARRATION
    if not (folder / duck_voice.INDEX).is_file():
        say(f'  没有找到 WonderDuck 的声音：{folder}')
        return 0
    try:
        done = duck_voice.pack(folder, private / duck_voice.FILE)
    except (OSError, ValueError) as exc:
        say(f'  WonderDuck 的声音没有收进来：{exc}')
        return 1
    say(f'  已保存 WonderDuck 的声音：{done["skills"]} 个技能、{done["lines"]} 句、{done["bytes"] / 1e6:.1f} MB')
    return 0


def build_wonderduck(out, private):
    """``<kit>/wonderduck``: the WonderDuck's packages, next to the Microduck's and on the same engine."""
    if not (private / 'shows').is_dir():
        say(f'没有找到 WonderDuck 的资料目录 {private}：应用里 WonderDuck 显示为不能添加')
        return
    place = out / wonderduck_kit.KIT_SUBDIR
    (place / 'shows').mkdir(parents=True)
    shows = {}
    for show in wonderduck_packages():
        path, name = private / 'shows' / show['package'], show.get('bundle') or show['id']
        if not path.is_file() or sha256(path) != show['sha256']:
            say(f'  WonderDuck 的 {name} 没有登记的那一份技能模型包，没有收进套件')
            continue
        shutil.copyfile(path, place / 'shows' / (name + '.zip'))
        shows[name] = {'package': show['package'], 'sha256': show['sha256'], 'size': path.stat().st_size}
    training = private / 'training.json'
    if training.is_file():
        shutil.copyfile(training, place / 'training.json')
    curves = private / duck_kit.CURVES_FILE
    if curves.is_file():
        shutil.copyfile(curves, place / duck_kit.CURVES_FILE)
    extra = {}
    for name, _what in WONDERDUCK_EXTRA:
        extra[name.split('.')[0]] = (private / name).is_file()
        if extra[name.split('.')[0]]:
            shutil.copyfile(private / name, place / name)
    extra['voice'] = wonderduck_voice(private, place)      # issue #104
    (place / 'NOTICE.txt').write_text(WONDERDUCK_NOTICE, encoding='utf-8')
    kit = {'schema': 'duck.kit.v1', 'built_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'shows': shows,
           'engine': {**wonderduck_kit.ENGINE, 'shared': True}, 'training': training.is_file(), 'curves': curves.is_file(), **extra, 'recordings': None}
    (place / 'kit.json').write_text(json.dumps(kit, ensure_ascii=False, indent=1), encoding='utf-8')
    size = sum(p.stat().st_size for p in place.rglob('*') if p.is_file())
    say(f'WonderDuck：{len(shows)} 个技能模型包，共 {size / 1e6:.1f} MB → {place}')


def wonderduck_voice(private, place):
    """``voice.zip`` into the kit when it reads back whole; what kit.json says of it (None without one)."""
    path = private / duck_voice.FILE
    if not path.is_file():
        say('  WonderDuck 没有声音：真机运行技能时不说话')
        return None
    try:
        lines = duck_voice.read(path)
    except (OSError, ValueError) as exc:
        say(f'  WonderDuck 的声音没有收进套件：{exc}')
        return None
    shutil.copyfile(path, place / duck_voice.FILE)
    return {'file': duck_voice.FILE, 'sha256': sha256(path), 'skills': len(lines), 'lines': sum(len(rows) for rows in lines.values())}


def wheels(cache, offline):
    """The wheel files of the engine for this Python, downloaded once."""
    cache.mkdir(parents=True, exist_ok=True)
    found = {}
    for name, version in WHEELS.items():
        have = sorted(cache.glob(f'{name}-{version}-*.whl'))
        if not have and not offline:
            done = subprocess.run([sys.executable, '-m', 'pip', 'download', '--no-deps', '--only-binary=:all:', '--dest', str(cache),
                                   f'{name}=={version}'], capture_output=True, text=True)
            if done.returncode:
                say(f'  下载 {name} {version} 失败：{done.stderr.strip()[-300:]}')
            have = sorted(cache.glob(f'{name}-{version}-*.whl'))
        if not have:
            return None
        found[name] = have[-1]
    return found


def build_engine(out, cache, offline):
    found = wheels(cache, offline)
    if found is None:
        say('  物理引擎的安装文件不全（没有网络，也没有以前下载的）：这次的套件里没有引擎')
        return False
    engine = out / 'engine'
    for name, wheel in found.items():
        with zipfile.ZipFile(wheel) as archive:
            for member in archive.infolist():
                target = (engine / member.filename).resolve()
                if not target.is_relative_to(engine.resolve()):
                    raise SystemExit(f'{wheel.name} 里有不该有的路径')
                if '.dist-info/' in member.filename or '.data/' in member.filename or member.filename.endswith('_test.py'):
                    continue
                archive.extract(member, engine)
                mode = (member.external_attr >> 16) & 0o777
                if mode and not member.is_dir():
                    os.chmod(target, mode | 0o600)
    for name in PRUNE:
        path = engine / name
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    # onnxruntime's Python module has the whole library inside; the separate C library is for other programs.
    for path in (engine / 'onnxruntime' / 'capi').glob('libonnxruntime*.dylib'):
        path.unlink()
    thin(engine)
    return True


def thin(engine):
    """On a Mac, keep only this computer's architecture of a library built for two (half the size)."""
    if sys.platform != 'darwin' or not shutil.which('lipo'):
        return
    arch = os.uname().machine
    for path in [*engine.rglob('*.so'), *engine.rglob('*.dylib')]:
        listed = subprocess.run(['lipo', '-archs', str(path)], capture_output=True, text=True)
        if listed.returncode or arch not in listed.stdout.split() or len(listed.stdout.split()) < 2:
            continue
        part = path.with_name(path.name + '.thin')
        if subprocess.run(['lipo', '-thin', arch, str(path), '-output', str(part)], capture_output=True).returncode == 0:
            os.replace(part, path)
        else:
            part.unlink(missing_ok=True)


def build(args):
    out, private = Path(args.out), private_dir(args.private)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    if not (private / 'shows').is_dir():
        say(f'没有找到小鸭的资料目录 {private}：套件是空的，应用里小鸭显示为不能添加')
        return 0
    build_wonderduck(out, wonderduck_private(args.wonderduck_private, private))       # issue #101: on the same engine
    (out / 'shows').mkdir()
    shows = {}
    for show in duck_kit.PACKAGED:
        path = private / 'shows' / show['package']
        if not path.is_file():
            say(f'  没有 {show["id"]} 的技能模型包')
            continue
        if sha256(path) != show['sha256']:
            say(f'  {show["id"]} 的技能模型包不是登记的那一份，没有收进套件')
            continue
        shutil.copyfile(path, out / 'shows' / (show['id'] + '.zip'))
        shows[show['id']] = {'package': show['package'], 'sha256': show['sha256'], 'size': path.stat().st_size}
    has_engine = build_engine(out, Path(args.wheels), args.offline)
    training = private / 'training.json'
    if training.is_file():
        shutil.copyfile(training, out / 'training.json')
    recordings = private / 'recordings' / duck_kit.RECORDINGS['file']        # issue #79
    has_recordings = recordings.is_file() and sha256(recordings) == duck_kit.RECORDINGS['sha256']
    if has_recordings:
        shutil.copyfile(recordings, out / duck_kit.RECORDINGS['kit'])
    else:
        say('  没有登记的录像包：这次的套件里没有逐场录像')
    (out / 'NOTICE.txt').write_text(NOTICE.format(**duck_kit.ENGINE), encoding='utf-8')
    kit = {'schema': 'duck.kit.v1', 'built_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'shows': shows,
           'engine': {**duck_kit.ENGINE, 'python': f'{sys.version_info[0]}.{sys.version_info[1]}', 'present': has_engine},
           'training': training.is_file(),
           'recordings': {'file': duck_kit.RECORDINGS['file'], 'sha256': duck_kit.RECORDINGS['sha256']} if has_recordings else None}
    (out / 'kit.json').write_text(json.dumps(kit, ensure_ascii=False, indent=1), encoding='utf-8')
    size = sum(p.stat().st_size for p in out.rglob('*') if p.is_file())
    say(f'小鸭套件：{len(shows)} 个技能模型包，引擎{"已" if has_engine else "未"}收入，录像{"已" if has_recordings else "未"}收入，共 {size / 1e6:.1f} MB → {out}')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    commands = parser.add_subparsers(dest='command', required=True)
    one = commands.add_parser('collect')
    one.add_argument('--from', dest='source', required=True)
    one.add_argument('--private', default='')
    one.add_argument('--no-training', action='store_true')
    one.add_argument('--wonderduck', default='', help='the WonderDuck training project (issue #101), e.g. ~/code/wonderduck-rl')
    one.add_argument('--wonderduck-private', default='')
    two = commands.add_parser('build')
    two.add_argument('--out', default=str(ROOT / '.build' / 'duck-kit'))
    two.add_argument('--private', default='')
    two.add_argument('--wheels', default=str(ROOT / '.build' / 'duck-kit-wheels'))
    two.add_argument('--offline', action='store_true')
    two.add_argument('--wonderduck-private', default='')
    args = parser.parse_args(argv)
    return collect(args) if args.command == 'collect' else build(args)


if __name__ == '__main__':
    sys.exit(main())
