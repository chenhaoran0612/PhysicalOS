"""Synthesize the local score and encode the finished music-only cut."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

PROJECT = Path(__file__).resolve().parent.parent
OUTPUT = PROJECT / 'out' / 'codex'
MOVIE = OUTPUT.parent / 'physical-os-promo-codex.mp4'


def music():
    spec = importlib.util.spec_from_file_location('music_pulse', PROJECT / 'tools' / 'music_pulse.py')
    pulse = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(pulse)
    pulse.PAGE = PROJECT / 'codex'
    pulse.AUDIO = OUTPUT
    pulse.main()


def assemble():
    data = (PROJECT / 'codex' / 'data.js').read_text(encoding='utf-8')
    timeline = json.loads(data[data.index('{'):data.rindex('}') + 1])
    fps = timeline['fps']
    frame_count = round(fps * timeline['duration'])
    frames = OUTPUT / 'frames'
    missing = [i for i in range(frame_count) if not (frames / f'{i:05d}.jpg').is_file()]
    if missing:
        raise SystemExit(f'{len(missing)} missing frames, starting at {missing[0]:05d}.jpg')
    staging = OUTPUT / MOVIE.name
    subprocess.run([
        'ffmpeg', '-hide_banner', '-loglevel', 'warning', '-y', '-framerate', str(fps),
        '-start_number', '0', '-i', str(frames / '%05d.jpg'), '-i', str(OUTPUT / 'music.wav'),
        '-map', '0:v:0', '-map', '1:a:0', '-frames:v', str(frame_count), '-t', str(timeline['duration']),
        '-vf', 'scale=in_range=pc:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709',
        '-c:v', 'libx264', '-preset', 'fast', '-crf', '17', '-pix_fmt', 'yuv420p', '-r', str(fps),
        '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
        '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(staging),
    ], check=True)
    staging.replace(MOVIE)
    print(MOVIE)


if __name__ == '__main__':
    if sys.argv[1:] == ['--music']:
        music()
    elif len(sys.argv) == 1:
        assemble()
    else:
        raise SystemExit('Usage: python3 codex/assemble.py [--music]')
