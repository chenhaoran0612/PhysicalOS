"""A driving electronic bed for the tech cut, synthesised here so that no outside recording is needed.

D minor at 110 beats a minute: a pad, a sixteenth-note arpeggio with an echo, a pulsing sub bass and a soft
kick. Every scene starts with a low hit and is led in by a rising noise sweep; the scene starts are read
from the cut's data.js. Writes assets/audio-<variant>/music.wav (stereo, 44.1 kHz).

Usage: PROMO_VARIANT=tech python3 tools/music_pulse.py
"""
import json
import os
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
VARIANT = os.environ.get('PROMO_VARIANT', '')
PAGE = ROOT / (VARIANT or 'src')
AUDIO = ROOT / 'assets' / (f'audio-{VARIANT}' if VARIANT else 'audio')

RATE = 44100
BEAT = 60 / 110
STEP = BEAT / 4                      # a sixteenth note
SPAN = 8 * BEAT                      # one chord lasts two bars
CHORDS = [                           # MIDI: bass note, chord notes — D minor, B flat, F, C
    (38, [62, 65, 69, 72]),
    (34, [58, 62, 65, 70]),
    (41, [60, 65, 69, 72]),
    (36, [60, 64, 67, 72]),
]
ARP = [0, 1, 2, 3, 2, 1, 2, 3, 0, 2, 1, 3, 2, 3, 1, 2]          # which chord note each sixteenth plays
RISE, FADE_OUT, CALM_TAIL = 2.2, 4.5, 11.0
hz = lambda note: 440.0 * 2 ** ((note - 69) / 12)
clock = lambda length: np.arange(int(length * RATE)) / RATE


def pad(notes, length):
    t = clock(length)
    tone = np.zeros_like(t)
    for note in notes:
        for detune in (-0.006, 0.0, 0.007):
            f = hz(note - 12) * (1 + detune)
            tone += sum(np.sin(2 * np.pi * k * f * t) / k ** 1.6 for k in (1, 2, 3, 4, 5))
    swell = np.minimum(1, t / 1.2) * np.minimum(1, (length - t) / 1.2)
    return tone / (len(notes) * 3) * swell


def pluck(note):
    t = clock(0.5)
    f = hz(note)
    body = np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-9 * t) + 0.25 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-14 * t)
    return body * np.exp(-7.5 * t) * np.minimum(1, t / 0.003)


def bass(note):
    t = clock(STEP * 1.9)
    f = hz(note)
    return (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2 * f * t)) * np.exp(-5 * t) * np.minimum(1, t / 0.006)


def kick():
    t = clock(0.32)
    sweep = 46 + 90 * np.exp(-28 * t)
    return np.sin(2 * np.pi * np.cumsum(sweep) / RATE) * np.exp(-11 * t)


def hat(rng):
    t = clock(0.05)
    noise = rng.standard_normal(len(t))
    return np.diff(noise, prepend=0) * np.exp(-90 * t)             # the difference keeps only the bright part


def riser(rng, length):
    t = clock(length)
    noise = rng.standard_normal(len(t))
    smooth = np.convolve(noise, np.ones(24) / 24, mode='same')
    bright = noise - smooth
    return (smooth * (1 - t / length) + bright * (t / length)) * (t / length) ** 2.4


def hit():
    t = clock(2.6)
    boom = np.sin(2 * np.pi * np.cumsum(38 + 60 * np.exp(-9 * t)) / RATE) * np.exp(-2.2 * t)
    return boom * np.minimum(1, t / 0.004)


def place(track, clip, at, gain=1.0):
    begin = int(at * RATE)
    if begin < 0:
        clip, begin = clip[-begin:], 0
    end = min(len(track), begin + len(clip))
    if begin < len(track):
        track[begin:end] += clip[:end - begin] * gain


def echo(track, delay, feedback, repeats=4):
    out = track.copy()
    shift = int(delay * RATE)
    for n in range(1, repeats + 1):
        out[shift * n:] += track[:-shift * n] * feedback ** n
    return out


def scene_starts():
    text = (PAGE / 'data.js').read_text(encoding='utf-8')
    promo = json.loads(text[text.index('{'):text.rindex('}') + 1])
    return [scene['start'] for scene in promo['scenes']], promo['duration']


def main():
    starts, seconds = scene_starts()
    drive_from, calm_from = starts[1], seconds - CALM_TAIL          # the beat enters with the second scene
    size = int(seconds * RATE)
    rng = np.random.default_rng(95)
    pads, arps, low, drums, sweeps = (np.zeros(size) for _ in range(5))
    for index in range(int(seconds / SPAN) + 1):
        at = index * SPAN
        root, notes = CHORDS[index % len(CHORDS)]
        place(pads, pad(notes, SPAN + 1.2), at - 0.6)
        for step in range(32):
            when = at + step * STEP
            if when >= seconds:
                break
            driving = drive_from <= when < calm_from
            if driving or step % 4 == 0:
                octave = 12 if (step // 16) % 2 else 0
                place(arps, pluck(notes[ARP[step % 16]] + octave), when, (0.9 if step % 4 == 0 else 0.55) * (1.0 if driving else 0.5))
            if step % 2 == 0 and when >= drive_from - 4 * BEAT:
                place(low, bass(root), when, 1.0 if step % 8 == 0 else 0.6)
            if driving and step % 4 == 0:
                place(drums, kick(), when, 0.9)
            if driving and step % 2 == 1:
                place(drums, hat(rng), when, 0.1 if step % 4 == 1 else 0.06)
    for start in starts[1:]:
        place(sweeps, riser(rng, RISE), start - RISE, 0.5)
        place(low, hit(), start, 1.5)
    arps = echo(arps, STEP * 3, 0.45)
    left = pads * 0.42 + arps * 0.2 + low * 0.34 + drums * 0.3 + sweeps * 0.2
    right = pads * 0.42 + np.roll(arps, int(0.014 * RATE)) * 0.2 + low * 0.34 + drums * 0.3 + np.roll(sweeps, int(0.009 * RATE)) * 0.2
    mix = np.stack([left, right], axis=1)
    t = np.arange(size) / RATE
    mix *= (np.minimum(1, t / 1.5) * np.clip((seconds - t) / FADE_OUT, 0, 1))[:, None]
    mix = np.tanh(mix * 1.4 / np.max(np.abs(mix))) * 0.85           # a soft ceiling keeps the hits from clipping
    AUDIO.mkdir(parents=True, exist_ok=True)
    with wave.open(str(AUDIO / 'music.wav'), 'wb') as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((mix * 32767).astype('<i2').tobytes())
    print(AUDIO / 'music.wav', seconds)


if __name__ == '__main__':
    main()
