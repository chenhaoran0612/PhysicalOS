"""Original 120 BPM funk score for the nine-duck solo showcase.

Synthesize a bar at a time into a section buffer. Hits use the measured time
in the score, so making a sync point audible never resamples a robot's motion.
"""
from functools import lru_cache
import math
from pathlib import Path
import wave

import numpy as np

RATE = 48_000
BAR = 2.0
# Dm9, G13, B-flat maj9, A7. Root, keys voicing, and a melodic colour set.
CHANGES = (
    (38, (53, 60, 64, 69), (62, 65, 69, 72, 76)),
    (31, (53, 59, 64, 69), (62, 64, 67, 69, 71)),
    (34, (53, 57, 60, 62), (60, 62, 65, 69, 72)),
    (33, (52, 55, 61, 64), (61, 64, 67, 69, 73)),
)
# Kick pattern and horn answer in swung sixteenth notes. Each skill gets
# a separate pocket; melodic calls share a motif between sections.
PARTS = {
    'opening': ((0, 8), ((2, 0), (6, 1), (10, 2))),
    'flash_step': ((0, 3, 6, 8, 11, 14), ((0, 0), (3, 2), (6, 3), (9, 2), (14, 4))),
    'penalty': ((0, 6, 8, 10, 15), ((3, 3), (5, 3), (7, 2), (14, 0))),
    'water': ((0, 7, 10), ((2, 4), (5, 3), (8, 2), (13, 1))),
    'drunk_circle': ((0, 3, 7, 11, 14), ((0, 1), (3, 2), (6, 3), (9, 4), (12, 2), (15, 1))),
    'recharge': ((0, 8, 14), ((4, 0), (12, 2))),
    'floor_spin': ((0, 4, 8, 12), ((0, 0), (2, 1), (4, 2), (6, 3), (8, 4), (11, 2), (14, 0))),
    'bow_roll': ((0, 3, 8, 11), ((2, 2), (7, 1), (10, 0), (13, 2))),
    'ensemble': ((0, 4, 6, 8, 12, 15), ((0, 0), (3, 2), (6, 3), (10, 4), (14, 2))),
    'false_ending': ((0,), ()),
    'last_beat': ((0, 6, 8, 11), ((0, 0), (3, 1), (7, 2), (14, 0))),
}


def _seconds(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError('Expected finite musical time in seconds')
    return value


def _schedule(score):
    end = _seconds(score['duration_s'])
    if not 0 < end <= 600 or score['bpm'] != 120:
        raise ValueError('The score requires 120 BPM and a duration up to 600 seconds')
    previous = 0
    for section in score['sections']:
        a, b = _seconds(section['start_s']), _seconds(section['end_s'])
        if section['id'] not in PARTS or a != previous or not a < b <= end:
            raise ValueError('Expected adjacent known music sections spanning the score')
        if any(not a <= _seconds(t) < b for t in section.get('accents_s', ())):
            raise ValueError('Hit outside its section')
        for start, stop in section.get('breaks_s', ()):
            if not a <= _seconds(start) < _seconds(stop) <= b:
                raise ValueError('Break outside its section')
        previous = b
    if previous != end:
        raise ValueError('Incomplete musical timeline')


@lru_cache(maxsize=192)
def _voice(kind, note=0, length=.25):
    t = np.arange(round(length*RATE)) / RATE
    angle = 2*np.pi*t
    phase = angle * (440 * 2**((note-69)/12))
    # Separate, repeatable one-shots. No samples or soundfonts are required.
    rng = np.random.default_rng(106)
    noise = np.diff(rng.standard_normal(len(t)+1)) * .25
    if kind == 'kick':
        sweep = 2*np.pi*(51*t + 1.8*(1-np.exp(-70*t)))
        sound = .9*np.sin(sweep)*np.exp(-15*t) + noise*np.exp(-550*t)
    elif kind == 'snare':
        shell = .38*np.sin(angle*185)*np.exp(-28*t)
        sound = shell + 1.2*noise*np.exp(-20*t) + .13*np.sin(angle*337)*np.exp(-33*t)
    elif kind in ('hat', 'wash'):
        sound = noise*np.exp((-60 if kind == 'hat' else -5)*t)
    elif kind == 'bass':
        bend = phase + .16*(1-np.exp(-220*t))
        sound = (.72*np.sin(bend)+.27*np.sin(2*bend)+.13*np.sin(3*bend))*np.exp(-3*t)
    elif kind == 'keys':
        sound = np.sin(phase+1.1*np.exp(-14*t)*np.sin(phase*3))*np.exp(-5*t)
    elif kind == 'pad':
        sound = (.6*np.sin(phase)+.3*np.sin(phase*1.002)+.1*np.sin(phase*2))*np.exp(-.38*t)
    else:
        bend = phase + .42*np.exp(-60*t) + .06*np.sin(6*angle)
        sound = (.69*np.sin(bend)+.25*np.sin(bend*2)+.11*np.sin(bend*3))*np.exp(-4*t)
    attack = .001 if kind in ('kick', 'hat', 'snare') else .006
    return (sound*np.minimum(t/attack, 1)*np.minimum((length-t)/.028, 1)).astype('f4')


def _hit(mix, time, sound, volume, pan=0.):
    start = round(time*RATE)
    if start >= len(mix):
        return
    chunk = mix[start:start+len(sound)]
    note = sound[:len(chunk)] * volume
    chunk[:, 0] += note * math.sqrt(1-pan)
    chunk[:, 1] += note * math.sqrt(1+pan)


def _punch(mix, time, chord, power):
    root, keys, _ = chord
    _hit(mix, time, _voice('kick'), .82*power)
    _hit(mix, time, _voice('wash', 0, .75), .42*power, .25)
    _hit(mix, time, _voice('bass', root, .38), .52*power)
    for i, note in enumerate(keys):
        _hit(mix, time, _voice('horn', note+12, .34), .15*power, .28*(-1)**i)


def _bar(mix, name, bar, count):
    kicks, melody = PARTS[name]
    root, keys, scale = CHANGES[(bar//2) % 4]
    at = bar*BAR

    def tick(step):
        return at + step*.125 + .014*(step % 2)

    thin = (name == 'opening' and bar < 4) or (name == 'last_beat' and bar < 6)
    quiet = thin or name in ('water', 'recharge')
    if not thin:
        for step in kicks:
            _hit(mix, tick(step), _voice('kick'), .73 if step % 4 == 0 else .49)
        for step in (4, 12):
            _hit(mix, tick(step), _voice('snare'), .62, -.09)
        if bar % 4 == 3 and not quiet:
            for step in (10, 13, 14, 15):
                _hit(mix, tick(step), _voice('snare'), .22 + (step-10)*.049, (step-13)*.19)
    for step in range(0, 16, 2 if quiet or bar % 4 < 2 else 1):
        level = (.12, .07, .24, .09)[step % 4]
        _hit(mix, tick(step), _voice('hat'), level*(.6 if thin else 1.), .37*(-1)**bar)
    if not thin:
        for i, step in enumerate(kicks):
            tone = (0, 12, 7, 0, 12, 7)[i]
            _hit(mix, tick(step), _voice('bass', root+tone, .21 if step % 4 == 0 else .12), .44)
    for step in ((0, 10) if quiet else ((2, 7, 10) if bar % 2 == 0 else (3, 6, 11, 14))):
        for i, note in enumerate(keys):
            _hit(mix, tick(step), _voice('keys', note, .46 if quiet else .16), .093, .42*(-1)**i)
    if bar % 4 in (0, 3) or thin or name == 'ensemble':
        for step, index in melody:
            # In the second eight bars the horn answers in contrary motion.
            note = scale[index if bar < 8 else 4-index] + (12 if name == 'water' else 0)
            length = .31 if quiet else .18
            _hit(mix, tick(step), _voice('horn', note, length), .23, -.18)
            _hit(mix, tick(step)+.375, _voice('keys', note, .23), .085, .58)
    if bar == count-1:
        _hit(mix, at+1.5, _voice('wash', 0, .45)[::-1], .26, -.15)


def _fade(mix, start, stop):
    length = min(round(RATE*.012), stop-start)
    if length > 0:
        mix[stop-length:stop] *= np.linspace(1, 0, length, dtype='f4')[:, None]


def _coda(mix):
    """One sit-down hit, six seconds of descending keys, then a quiet tonic."""
    _punch(mix, 0, CHANGES[0], 1.15)
    for step, note in enumerate((76, 72, 69, 65, 64, 62)):
        _hit(mix, step+.5, _voice('keys', note, .95), .21, .28*(-1)**step)
    for at, chord in ((0, 0), (2, 1), (4, 3), (6, 0), (8, 0), (12, 0)):
        for i, note in enumerate(CHANGES[chord][1]):
            _hit(mix, at, _voice('pad', note, 2.3 if at < 8 else 4.), .069, .32*(-1)**i)
    _hit(mix, 6, _voice('keys', 74, 1.), .21)
    tail = mix[8*RATE:]
    tail *= np.linspace(1, 0, len(tail), dtype='f4')[:, None]


def _finale(mix, section):
    """Four eight-bar unison phrases followed by an eight-bar coda."""
    refrain = 8*BAR
    pickup = section['end_s']-section['start_s']-5*refrain
    for i in range(int(pickup/BAR)):
        _bar(mix, 'ensemble', i, int(pickup/BAR))
    downbeats = {pickup + i*refrain for i in range(4)}
    for time in sorted(downbeats):
        phrase = mix[round(time*RATE):round((time+refrain)*RATE)]
        for i in range(8):
            _bar(phrase, 'ensemble', i, 8)
        _fade(phrase, 0, len(phrase))
    sit = pickup + 4*refrain
    offsets = {t-section['start_s'] for t in section.get('accents_s', ())}
    for t in sorted(offsets | downbeats):
        if t < sit:
            chord_time = t-pickup if t >= pickup else t
            _punch(mix, t, CHANGES[int(chord_time//(2*BAR)) % 4], 1.)
    _coda(mix[round(sit*RATE):])


def _render(section, final=False):
    start = section['start_s']
    duration = section['end_s'] - start
    mix = np.zeros((round(section['end_s']*RATE)-round(start*RATE), 2), dtype='f4')
    name = section['id']
    if final and name == 'ensemble' and duration >= 40*BAR and duration % BAR == 0:
        _finale(mix, section)
    elif name == 'false_ending':
        _punch(mix, 0, CHANGES[0], 1.15)
    else:
        bars = math.ceil(duration/BAR)
        for i in range(bars):
            if name == 'last_beat' and i == bars-1:
                _punch(mix, i*BAR, CHANGES[0], 1.3)
            else:
                _bar(mix, name, i, bars)
        for time in section.get('accents_s', ()):
            offset = time-start
            _punch(mix, offset, CHANGES[int(offset//(2*BAR)) % 4], 1.)
    for a, b in section.get('breaks_s', ()):
        left, right = round(a*RATE)-round(start*RATE), round(b*RATE)-round(start*RATE)
        _fade(mix, 0, left)
        mix[left:right] = 0
        length = min(round(RATE*.002), len(mix)-right)
        mix[right:right+length] *= np.linspace(0, 1, length, dtype='f4')[:, None]
    _fade(mix, 0, len(mix))
    # Leave headroom for reconstructed peaks in the AAC video mix.
    return np.rint(22000*np.tanh(mix*1.12)).astype('<i2')


def write_music(score, path):
    """Write 48 kHz stereo PCM WAV aligned to the score's absolute timestamps."""
    _schedule(score)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as track:
        track.setparams((2, 2, RATE, round(score['duration_s']*RATE), 'NONE', 'not compressed'))
        for section in score['sections']:
            track.writeframesraw(_render(section, section['end_s'] == score['duration_s']).tobytes())
    return path
