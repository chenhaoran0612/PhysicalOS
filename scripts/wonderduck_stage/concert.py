"""Cut the continuous nine-duck performance on musical bars, with no motion retiming."""
import argparse
from functools import lru_cache
import json
import math
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .solo import POSITIONS, STARTS, TITLES, read_trace, validate_sources
from .run import write_json
from . import trio

FPS = 25
HIGHLIGHTS = ((0, 4), (36, 48), (74, 90), (116, 130), (152, 164), (192, 202), (240, 248), (304, 310))
COLORS = ((.12, .84, .78), (.14, .72, 1.), (.92, .38, .63),
          (1., .56, .15), (.47, .42, 1.), (1., .52, .19), (.19, .91, .71))


def frame_index(time_s):
    return round(time_s * 50)


def section(t):
    return sum(t >= start for start in (*STARTS, 232))


def shot(t, focus):
    """Return look-at, azimuth, distance and elevation for the director's cut."""
    number = section(t)
    x, y = focus
    close = [x, y, .126]
    wide = ([-.78, 0., .07], 180., 4.65, -13.)
    if number == 0:
        if t < 6 or 16 <= t < 22:
            return wide
        if t < 16:
            return [x, y, .127], 153 + (t-6)*3, .64 + .02*(t-6), -8.
        return close, 190., .72, -9.
    if number == 6:
        if t < 248 or 272 <= t < 280 or 300 <= t:
            return wide
        if 248 <= t < 256 or 280 <= t < 288:
            return [-1.05, -2.03 if t < 256 else 2.03, .12], 180., 2.65, -8.
        if t < 264 or 288 <= t < 296:
            return close, 177. + 8*math.sin(t*.6), .74, -8.
        return [-.5, 0., .14], 180., 3.28, -12.
    rel = t - STARTS[number-1]
    if rel < (18, 28, 22, 18, 22)[number-1]:
        az, dist, el = ((137., .65, -10.), (156., 1.06, -36.), (205., .83, -11.),
                        (146., .68, -13.), (115., .86, -9.))[number-1]
        if rel >= (12, 12, 12, 8, 4)[number-1]:
            az, dist, el = (185., .77, -9.)
        return close, az + 8*math.sin(.32*rel), dist, el
    if rel < 30:
        side = -1 if number % 2 else 1
        return [-.96, side*1.18, .14], 180.+side*12, 1.42, -7.
    if rel < 34:
        return wide
    return close, 190., .88, -10.


def _model(project, width, height):
    """In-memory scenic dressing. The original simulation XML stays untouched."""
    import mujoco as mj
    scene = (project / 'scene').resolve()
    xml = ET.parse(scene / 'scene.xml').getroot()
    xml.find('compiler').set('meshdir', str(scene / 'meshes'))
    asset, world = xml.find('asset'), xml.find('worldbody')
    for texture in asset.findall('texture'):
        asset.remove(texture)
    floor = asset.find("material[@name='stage_floor']")
    floor.attrib.clear()
    floor.attrib.update(name='stage_floor', rgba='.042 .061 .114 1', specular='.16', shininess='.34')
    world.find("geom[@name='floor']").set('size', '15 15 .02')
    for light in world.findall('light'):
        light.set('castshadow', 'false')
        if light.get('name') == 'sun':
            light.set('type', 'directional')
            light.set('diffuse', '.42 .42 .42')
    for name, rgba, emission in [('rim', '.2 .7 .9 1', '.84'), ('rail', '.14 .27 .45 1', '.56'),
                                  ('platform', '.095 .131 .205 1', '.04'), ('wall', '.025 .037 .074 1', '.18')]:
        ET.SubElement(asset, 'material', name=name, rgba=rgba, emission=emission, specular='.08')

    def geom(kind, pos, size, material):
        ET.SubElement(world, 'geom', type=kind, pos=' '.join(map(str, pos)),
                      size=' '.join(map(str, size)), material=material, contype='0', conaffinity='0')
    geom('box', (-3., 0, 2.), (.04, 16, 2.1), 'wall')
    for i in range(-24, 25):
        h = .14 + .36 * (.5+.5*math.cos(i*.74))**2
        geom('box', (-2.94, i*.22, h), (.008, .012, h), 'rail')
    for z in (.035, .071, 1.4):
        geom('box', (-2.92, 0, z), (.01, 12, .005), 'rim')
    for x, y in POSITIONS[1:]:
        geom('cylinder', (x, y, -.003), (.339, .0033), 'rail')
        geom('cylinder', (x, y, -.003), (.328, .0036), 'platform')
    for radius, z, material in ((1.11, .0001, 'rim'), (1.096, .0002, 'wall'),
                                (1.055, .0003, 'rail'), (1.046, .0004, 'platform')):
        geom('cylinder', (.32, 0, -.003), (radius, .003+z), material)
    for i in range(-8, 9):
        geom('box', (1.64, i*.45, .0001), (.009, .18, .0002), 'rim')
    model = mj.MjModel.from_xml_string(ET.tostring(xml, encoding='unicode'))
    model.vis.global_.offwidth, model.vis.global_.offheight = width, height
    model.vis.quality.offsamples = 2
    model.vis.headlight.ambient[:] = .25
    model.vis.headlight.diffuse[:] = .47
    return model


class Concert:
    def __init__(self, project, width=1280, height=720):
        import mujoco as mj
        self.mj = mj
        self.model = _model(project, width, height)
        self.data = mj.MjData(self.model)
        self.cam = mj.MjvCamera()
        self.cam.type = mj.mjtCamera.mjCAMERA_FREE
        self.opt = mj.MjvOption()
        self.opt.geomgroup[3:] = 0
        self.perturb = mj.MjvPerturb()
        self.view = mj.Renderer(self.model, height, width, max_geom=12000)

    def draw(self, t, poses, focus):
        mj = self.mj
        target, self.cam.azimuth, self.cam.distance, self.cam.elevation = shot(t, focus)
        self.cam.lookat[:] = target
        color = np.array(COLORS[section(t)])
        self.model.material('rim').rgba[:3] = color*(.64+.34*math.exp(-10*(t % .5)))
        self.model.material('rail').rgba[:3] = color*.45
        for i, (pose, offset) in enumerate(zip(poses, POSITIONS, strict=True)):
            self.data.qpos[:] = pose
            self.data.qpos[:2] += offset
            mj.mj_forward(self.model, self.data)
            if i == 0:
                self.view.update_scene(self.data, self.cam, self.opt)
                self.view.scene.flags[mj.mjtRndFlag.mjRND_SHADOW] = 0
            else:
                mj.mjv_addGeoms(self.model, self.data, self.opt, self.perturb,
                                mj.mjtCatBit.mjCAT_DYNAMIC, self.view.scene)
            self._shadow(self.data.qpos[:2])
        return self.view.render()

    def _shadow(self, xy):
        scene, mj = self.view.scene, self.mj
        for radius, alpha in ((.091, .16), (.065, .32)):
            mj.mjv_initGeom(scene.geoms[scene.ngeom], mj.mjtGeom.mjGEOM_ELLIPSOID,
                            np.array([radius, radius*.84, .0002]), np.array([*xy, .00088]),
                            np.eye(3).ravel(), np.array([.01, .013, .022, alpha], np.float32))
            scene.ngeom += 1


@lru_cache(maxsize=8)
def label(number, font):
    image = Image.new('RGBA', (470, 90))
    pen = ImageDraw.Draw(image)
    color = tuple(int(v*255) for v in COLORS[number])
    pen.rounded_rectangle((0, 8, 5, 69), radius=2, fill=color)
    pen.text((20, 0), TITLES[number], font=ImageFont.truetype(font, 30), fill='white',
             stroke_width=1, stroke_fill='#111824')
    pen.text((21, 49), 'WONDERDUCK   /   09     +     120 BPM', font=ImageFont.truetype(font, 14),
             fill='#f3f6ff', stroke_width=1, stroke_fill='#111824')
    return image


def compose(frame, t, font):
    image = Image.fromarray(frame)
    idx = section(t)
    badge = label(idx, font)
    image.paste(badge, (35, 27), badge)
    pen = ImageDraw.Draw(image)
    for i in range(4):
        x = image.width - 128 + i*24
        y = image.height - 40
        active = int(t*2) % 4 == i
        r = 6 if active else 3
        pen.ellipse((x-r, y-r, x+r, y+r), fill='#ffcf49' if active else '#8090a7')
    return image


def load_performance(root, short=False):
    duration = trio.DURATION if short else 320
    standing = False
    if short:
        score = json.loads((root / 'music_score.json').read_text())
        standing = score.get('standing_bookends', False)
        report = validate_sources(root, skills=trio.SKILLS, starts=trio.STARTS, duration=duration,
                                  observation_s=36, standing=standing)
    else:
        validate_sources(root)
    lead = read_trace(root / 'chain/lead.npz', duration)[1]
    group = [read_trace(root / f'ensemble/robot_{i:02}.npz', duration)[1] for i in range(1, 9)]
    poses = np.stack([lead, *group], axis=1)
    if standing:
        trio.check_standing(poses.swapaxes(0, 1), report['skills'])
    # Smooth only the tracking camera. No filtering of the robot poses.
    padded = np.pad(lead[:, :2], ((18, 18), (0, 0)), mode='edge')
    focus = np.stack([np.convolve(v, np.ones(37)/37, mode='valid') for v in padded.T], axis=1)
    return poses, focus


def encode(root, camera, font, start, end, stills, short=False):
    poses, focus = load_performance(root, short)

    def frame(t):
        i = frame_index(t)
        shot_time = trio.source_time(t) if short else t
        return compose(camera.draw(shot_time, poses[i], focus[i]), shot_time, font)

    if stills:
        for t in ((3, 25, 51, 81, 120, 136, 144) if short else (3, 43, 85, 121, 155, 193, 240, 252, 304)):
            frame(t).save(root / f'frame-{t}.png')
        return
    ffmpeg = shutil.which('ffmpeg')
    output = root / f'part-{start:03d}.mp4'
    with subprocess.Popen([ffmpeg, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                           '-s', '1280x720', '-r', str(FPS), '-i', '-', '-an', '-c:v', 'libx264',
                           '-threads', '3', '-crf', '17', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
                           str(output)], stdin=subprocess.PIPE) as process:
        for n in range(start*FPS, end*FPS):
            process.stdin.write(frame(n/FPS).tobytes())
            if n % (10*FPS) == 0:
                print('render', n//FPS, '/', end, flush=True)
        process.stdin.close()
        if process.wait():
            raise RuntimeError('Video encoding failed')
    write_json(output.with_suffix('.json'), dict(start_s=start, end_s=end, fps=FPS, frames=(end-start)*FPS))


def finish(root, short=False):
    duration = trio.DURATION if short else 320
    ffmpeg = shutil.which('ffmpeg')
    parts, expected = [], 0
    while expected < duration:
        part = root / f'part-{expected:03d}.mp4'
        info = json.loads(part.with_suffix('.json').read_text())
        if info['fps'] != FPS or info['start_s'] != expected or not expected < info['end_s'] <= duration:
            raise ValueError('Video parts must cover the complete show in order')
        parts.append(f"file '{part.name}'")
        expected = info['end_s']
    playlist = root / 'parts.txt'
    playlist.write_text('\n'.join(parts) + '\n')
    movie = root / 'WonderDuck-09.mp4'
    subprocess.run([ffmpeg, '-v', 'error', '-y', '-f', 'concat', '-safe', '1', '-i', str(playlist),
                    '-i', str(root / 'music.wav'), '-c:v', 'copy', '-c:a', 'aac', '-b:a', '224k',
                    '-movflags', '+faststart', str(movie)], check=True)
    if short:
        return
    filters = []
    for i, (a, b) in enumerate(HIGHLIGHTS):
        filters.extend((f'[0:v]trim={a}:{b},setpts=PTS-STARTPTS[v{i}]',
                        f'[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS,afade=t=out:st={b-a-.02}:d=0.02[a{i}]'))
    clips = ''.join(f'[v{i}][a{i}]' for i in range(len(HIGHLIGHTS)))
    filters.append(f'{clips}concat=n={len(HIGHLIGHTS)}:v=1:a=1[v][a]')
    subprocess.run([ffmpeg, '-v', 'error', '-y', '-i', str(movie), '-filter_complex', ';'.join(filters),
                    '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17',
                    '-c:a', 'aac', '-b:a', '224k', '-movflags', '+faststart',
                    str(root / 'Highlights.mp4')], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--project', type=Path, default=Path('.build/wonderduck-stage/private/project'))
    parser.add_argument('--font', default='/System/Library/Fonts/Hiragino Sans GB.ttc')
    parser.add_argument('--start', type=int, default=0)
    parser.add_argument('--end', type=int)
    parser.add_argument('--trio', action='store_true')
    parser.add_argument('--stills', action='store_true')
    parser.add_argument('--finish', action='store_true')
    args = parser.parse_args()
    duration = trio.DURATION if args.trio else 320
    if args.end is None:
        args.end = duration
    if args.finish:
        return finish(args.root, args.trio)
    if not 0 <= args.start < args.end <= duration:
        parser.error('Invalid shot range')
    camera = Concert(args.project)
    try:
        encode(args.root, camera, args.font, args.start, args.end, args.stills, args.trio)
    finally:
        camera.view.close()


if __name__ == '__main__':
    main()
