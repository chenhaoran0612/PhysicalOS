"""Three-solo edit of the existing 120 BPM concert. Times are seconds."""
import argparse
import json
from pathlib import Path
import wave

import numpy as np

from .run import file_digest, write_json
from .solo import POSITIONS, clearance, read_trace, validate_sources

DURATION = 160
SKILLS = ('recharge', 'floor_spin', 'bow_roll')
STARTS = (16, 48, 80)
# Short start, short end, original music/camera start. Physics always uses short time.
CUTS = ((0, 16, 0), (16, 48, 112), (48, 80, 152), (80, 112, 192),
        (112, 144, 232), (144, 160, 304))


def source_time(seconds):
    for start, end, source in CUTS:
        if start <= seconds < end:
            return source + (seconds - start)
    raise ValueError('Time outside the 160 second programme')


def cut_music(original, output):
    """Splice the original PCM at bar boundaries, smoothing just the last 8 ms."""
    with wave.open(str(original), 'rb') as src:
        rate = src.getframerate()
        if (src.getnchannels(), src.getsampwidth(), src.getnframes()) != (2, 2, rate*320):
            raise ValueError('Expected the original 320 s stereo 16-bit rehearsal soundtrack')
        if original.resolve() == output.resolve():
            raise ValueError('The new soundtrack needs its own path')
        with wave.open(str(output), 'wb') as dest:
            dest.setparams((2, 2, rate, DURATION*rate, 'NONE', 'not compressed'))
            for start, end, source in CUTS:
                src.setpos(source*rate)
                count = (end-start)*rate
                frames = np.frombuffer(src.readframes(count), dtype='<i2').reshape(count, 2).copy()
                fade = max(1, round(.008*rate))
                frames[-fade:] = np.rint(frames[-fade:] * np.linspace(1, 0, fade)[:, None])
                dest.writeframesraw(frames.tobytes())


def check_standing(poses, skills):
    """Only the lead may enter a low posture, and only within an actual skill."""
    if poses.shape != (9, DURATION*50 + 1, 21) or len(skills) != len(STARTS):
        raise ValueError('Expected nine complete 50 Hz traces and three solos')
    times = np.arange(poses.shape[1]) / 50
    active = np.zeros_like(times, dtype=bool)
    for row, start in zip(skills, STARTS):
        if row['start_s'] != start or not start < row['end_s'] < start + 32:
            raise ValueError('Unrecognised lead skill interval')
        active |= (times >= start) & (times < row['end_s'])
    # Vertical component of the trunk's local up vector from the free joint.
    up = 1 - 2 * (poses[:, :, 4]**2 + poses[:, :, 5]**2)
    upright = (poses[:, :, 2] > .095) & (up > .95)
    required = np.ones_like(upright)
    required[0] = ~active
    invalid = np.argwhere(required & ~upright)
    if len(invalid):
        robot, tick = invalid[0]
        raise ValueError(f'Robot {robot} left its standing pose at {times[tick]:.2f} s')
    return {'standing_at_start': int(upright[:, 0].sum()), 'standing_at_end': int(upright[:, -1].sum()),
            'observer_min_height_m': float(poses[1:, :, 2].min()), 'samples_per_robot': len(times),
            'lead_low_pose_exceptions': [[s['start_s'], s['end_s']] for s in skills]}


def prepare(root, original, *, standing=False):
    report = validate_sources(root, skills=SKILLS, starts=STARTS, duration=DURATION,
                              observation_s=36, standing=standing)
    group = [read_trace(root / f'ensemble/robot_{i:02}.npz', DURATION)[1] for i in range(1, 9)]
    lead = read_trace(root / 'chain/lead.npz', DURATION)[1]
    poses = np.stack([lead, *group])
    posture = check_standing(poses, report['skills']) if standing else None
    formation = clearance(poses, POSITIONS)
    if not formation['passed']:
        raise ValueError('The sampled solo path crosses the required formation gap')
    source_score = json.loads((original / 'music_score.json').read_text())
    sections = []
    for start, end, source in CUTS:
        part = next(p for p in source_score['sections'] if p['start_s'] <= source < p['end_s'])
        offset = source-start
        hits = [round(t-offset, 3) for t in part['accents_s'] if source <= t < end+offset]
        breaks = [[round(a-offset, 3), round(b-offset, 3)] for a, b in part['breaks_s']
                  if source <= a < b <= end+offset]
        sections.append(dict(id=part['id'] if start < 144 else 'coda', start_s=start, end_s=end,
                             source_s=source, accents_s=hits, breaks_s=breaks))
    cut_music(original / 'music.wav', root / 'music.wav')
    score = dict(duration_s=DURATION, bpm=120, meter='4/4', robot_count=9, sections=sections,
                 original_wav_sha256=file_digest(original / 'music.wav'), positions_xy_m=POSITIONS,
                 skill_sha256=report['skill_sha256'], formation_check=formation,
                 inter_robot_collisions=False, speed=1, standing_bookends=standing, posture_check=posture)
    write_json(root / 'music_score.json', score)
    return score


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--standing', action='store_true')
    parser.add_argument('--original', type=Path, default=Path('artifacts/wonderduck-stage/solo-002'))
    args = parser.parse_args()
    print(prepare(args.root, args.original, standing=args.standing)['formation_check'])
