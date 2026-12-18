"""Build the nine-duck music edit from measured MuJoCo motion at native speed."""
import argparse
import json
from pathlib import Path

import numpy as np

from .run import file_digest, write_json

SKILLS = ('water', 'drunk_circle', 'recharge', 'floor_spin', 'bow_roll')
TITLES = ('九只开场', '单脚探水', '醉鸭不倒',
          '没电了，又满了', '地板舞定格', '鞠躬鞠过头', '九只同拍')
# These indices select phrases in the original judges' phase lists.
PHRASES = dict(water=(4, 6, 8, 9),
               drunk_circle=(1, 2, 3, 4, 5, 6, 7, 8), recharge=(1, 3, 4, 5, 6),
               floor_spin=(1, 2, 3, 4, 5, 6, 7), bow_roll=(1, 2, 3, 5, 6, 8, 9))
# World metres, audience at +X, wings in screen order from left to right.
POSITIONS = ((0., 0.), (-1.55, -3.42), (-1.3, -2.52), (-1.05, -1.62),
             (-.8, -.72), (-.8, .72), (-1.05, 1.62), (-1.3, 2.52), (-1.55, 3.42))
STARTS = (32, 72, 112, 152, 192)


def read_trace(path, seconds):
    with np.load(path, allow_pickle=False) as data:
        times, poses = data['times'], data['qpos']
    if (times.ndim != 1 or len(times) < 2 or poses.shape != (len(times), 21)
            or not np.isfinite(poses).all() or not np.isfinite(times).all()
            or abs(times[0]) > 1e-6 or times[-1] < seconds - .001
            or not np.allclose(np.diff(times), .02, atol=1e-5)):
        raise ValueError(f'{path}: expected a complete finite 50 Hz duck trajectory')
    return times, poses


def measured_hits(times, poses, landmarks):
    """Accent actual rapid movement within 240 ms of reference phase changes."""
    speed = np.linalg.norm(np.diff(poses[:, 7:], axis=0), axis=1)
    hits = []
    for at in landmarks:
        window = np.flatnonzero(np.abs(times[1:] - at) <= .24)
        if not len(window):
            raise ValueError('Phrase outside the recorded skill')
        attack = times[1:][window[np.argmax(speed[window])]]
        hits.append(round(float(attack), 3))
    return sorted(set(hits))


def build_music_score(hits):
    ids = ('opening', *SKILLS, 'ensemble')
    edges = [0, *STARTS, 232, 320]
    extras = {'opening': [0, 8, 16, 24], 'ensemble': [232, 240, 256, 272, 288, 304]}
    sections = []
    for i, key in enumerate(ids):
        start, end = edges[i:i+2]
        accents = hits[key] if key in SKILLS else extras[key]
        if (key in SKILLS and not accents) or any(not start <= t < end for t in accents):
            raise ValueError(f'Invalid accents for {key}')
        breaks = {'recharge': [[120., 122.]], 'floor_spin': [[156., 156.5]],
                  'bow_roll': [[193.84, 194.25]]}.get(key, [])
        sections.append(dict(id=key, title=TITLES[i], start_s=start, end_s=end,
                             accents_s=accents, breaks_s=breaks))
    return dict(bpm=120, meter='4/4', duration_s=320, robot_count=9, sections=sections,
                positions_xy_m=POSITIONS, speed=1, inter_robot_collisions=False)


def clearance(poses, positions):
    """Pairwise sampled trunk disks, not collision detection or a prop clearance test."""
    xy = poses[:, :, :2] + np.asarray(positions)[:, None, :]
    distances = [(float(np.linalg.norm(xy[i] - xy[j], axis=1).min()), i, j)
                 for i in range(9) for j in range(i+1, 9)]
    nearest, first, second = min(distances)
    return dict(minimum_gap_m=nearest - .5, pair=[first, second], body_radius_m=.25,
                required_gap_m=.1, passed=nearest >= .6, sample_hz=50)


def validate_sources(root, *, skills=SKILLS, starts=STARTS, duration=320, observation_s=84,
                     standing=False):
    """Reject an earlier ensemble take or a different solo before using its timeline."""
    for i in range(1, 9):
        path = root / f'ensemble/robot_{i:02}.npz'
        report = json.loads(path.with_suffix('.report.json').read_text())
        if (report.get('passed') is not True or report.get('observation_s') != observation_s
                or report.get('standing_bookends', False) is not standing
                or report.get('trajectory_sha256') != file_digest(path)):
            raise ValueError(f'{path.stem}: failed or mismatched observer take')
    report = json.loads((root / 'chain/report.json').read_text())
    cues = [(row['id'], row['start_s']) for row in report['skills']]
    posture = 'standing_still' if standing else 'seated_still'
    if (cues != list(zip(skills, starts)) or report['robot_resets_during_show'] != 0
            or report.get('standing_bookends', False) is not standing
            or not report['initial'][posture] or not report['final'][posture]
            or report['duration_s'] != duration):
        raise ValueError('Wrong solo programme or unstable finale')
    if standing and report.get('trajectory_sha256') != file_digest(root / 'chain/lead.npz'):
        raise ValueError('Lead trajectory differs from the standing take')
    with np.load(root / 'chain/lead.npz', allow_pickle=False) as trace:
        for row in report['skills']:
            for key in ('entry', 'handover', 'after_2s'):
                check = row[key]
                actual = trace['qpos'][round(check['at_s'] * 50), :3]
                if not check['standing_still'] or not np.allclose(actual, check['xyz_m'], atol=1e-8):
                    raise ValueError('Lead handover failed or its trajectory differs from the report')
    return report


def prepare(root):
    from .beat_audio import write_music
    report = validate_sources(root)
    times, lead = read_trace(root / 'chain/lead.npz', 320)
    group = [read_trace(root / f'ensemble/robot_{i:02}.npz', 320)[1] for i in range(1, 9)]
    hits = {}
    for start, key in zip(STARTS, SKILLS):
        reference = json.loads((root / f'skills/{key}.json').read_text())
        if (not reference['success'] or reference['id'] != key
                or reference['skill_sha256'] != report['skill_sha256'][key]):
            raise ValueError(f'Invalid reference for {key}')
        window = (times >= start) & (times < start + 40)
        landmarks = [reference['phases'][index]['at_s'] for index in PHRASES[key]]
        local = measured_hits(times[window] - start, lead[window], landmarks)
        hits[key] = [round(start + t, 3) for t in local]
    with np.load(root / 'chain/lead.npz', allow_pickle=False) as trace:
        # Use continuous-run events for the exposed solo accents, before the
        # post-landing rest. The judges' phase times are only rough guides.
        for key, field, lo, hi in (('water', 'mouth_xyz', 41, 44),
                                   ('bow_roll', 'right_foot_xyz', 193.4, 194)):
            mask = (times >= lo) & (times < hi)
            at = round(float(times[mask][np.argmin(trace[field][mask, 2])]), 3)
            hits[key] = sorted([t for t in hits[key] if abs(t-at) > .55] + [at])
    score = build_music_score(hits)
    score['lead_source'] = 'chain/lead.npz'
    score['formation_check'] = clearance(np.stack([lead, *group]), POSITIONS)
    write_json(root / 'music_score.json', score)
    write_music(score, root / 'music.wav')
    return score


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    print(prepare(parser.parse_args().root)['formation_check'])
