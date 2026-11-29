"""A music bed for the promo video, synthesised here so that no outside recording is needed.

A slow pad over four chords, a soft plucked pattern that enters with the second scene and a low sine
underneath. Writes assets/audio/music.wav (stereo, 44.1 kHz).

Usage: python3 tools/music.py [seconds]
"""
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 44100
BEAT = 60 / 72                      # seconds per beat
BAR = 4 * BEAT
CHORDS = [                          # MIDI notes: F maj7, A min7, C maj7, G 6
    (41, [53, 57, 60, 64]),
    (45, [57, 60, 64, 67]),
    (48, [55, 60, 64, 71]),
    (43, [55, 59, 62, 64]),
]
PLUCK_FROM, PLUCK_FULL, QUIET_FROM, FADE_OUT = 20.0, 44.0, 160.0, 5.0
hz = lambda note: 440.0 * 2 ** ((note - 69) / 12)


def pad(notes, length):
    t = np.arange(int(length * RATE)) / RATE
    tone = np.zeros_like(t)
    for note in notes:
        for detune in (-0.004, 0.0, 0.005):
            f = hz(note) * (1 + detune)
            tone += np.sin(2 * np.pi * f * t) + 0.32 * np.sin(2 * np.pi * 2 * f * t) + 0.1 * np.sin(2 * np.pi * 3 * f * t)
    swell = np.minimum(1, t / 1.6) * np.minimum(1, (length - t) / 1.6)
    return tone / (len(notes) * 3) * swell * (0.85 + 0.15 * np.sin(2 * np.pi * 0.2 * t))


def pluck(note, length=1.4):
    t = np.arange(int(length * RATE)) / RATE
    f = hz(note)
    return (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-6 * t)) * np.exp(-3.4 * t) * np.minimum(1, t / 0.004)


def place(track, clip, at, gain=1.0):
    begin = int(at * RATE)
    end = min(len(track), begin + len(clip))
    if begin < len(track):
        track[begin:end] += clip[:end - begin] * gain


def echo(track, delay, feedback, repeats=4):
    out = track.copy()
    shift = int(delay * RATE)
    for n in range(1, repeats + 1):
        out[shift * n:] += track[:-shift * n] * feedback ** n
    return out


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 180.0
    size = int(seconds * RATE)
    pads, plucks, low = np.zeros(size), np.zeros(size), np.zeros(size)
    span = 2 * BAR
    for index in range(int(seconds / span) + 1):
        at = index * span
        root, notes = CHORDS[index % len(CHORDS)]
        place(pads, pad(notes, span + 1.6), at - 0.8 if index else 0)
        t = np.arange(int(span * RATE)) / RATE
        place(low, np.sin(2 * np.pi * hz(root - 12) * t) * np.minimum(1, t / 0.4) * np.minimum(1, (span - t) / 0.4), at)
        pattern = [notes[0], notes[2], notes[1], notes[3], notes[2], notes[1], notes[3] + 12, notes[2]]
        for step in range(16):
            when = at + step * BEAT / 2
            if when < PLUCK_FROM or when > QUIET_FROM:
                continue
            level = 0.45 if when < PLUCK_FULL else 0.8
            if when < PLUCK_FULL and step % 2:
                continue
            place(plucks, pluck(pattern[step % 8] + 12), when, level * (1.0 if step % 4 == 0 else 0.7))
    plucks = echo(plucks, BEAT * 0.75, 0.42)
    left = pads * 0.5 + plucks * 0.16 + low * 0.2
    right = pads * 0.5 + np.roll(plucks, int(0.012 * RATE)) * 0.16 + low * 0.2
    mix = np.stack([left, right], axis=1)
    t = np.arange(size) / RATE
    envelope = np.minimum(1, t / 2.0) * np.clip((seconds - t) / FADE_OUT, 0, 1)
    mix *= envelope[:, None]
    mix *= 0.8 / np.max(np.abs(mix))
    out = Path(__file__).resolve().parent.parent / 'assets' / 'audio' / 'music.wav'
    with wave.open(str(out), 'wb') as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((mix * 32767).astype('<i2').tobytes())
    print(out, seconds)


if __name__ == '__main__':
    main()
