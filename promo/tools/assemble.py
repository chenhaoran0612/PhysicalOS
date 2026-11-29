"""Puts the rendered frames, the voice and the music together.

Reads out/frames/%05d.jpg, the voice clips under assets/audio, assets/audio/music.wav and src/data.js; writes
out/physical-os-promo.mp4 (voice + music) and out/physical-os-promo-music-only.mp4 (music and subtitles only).

Usage: python3 tools/assemble.py
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'out'
MUSIC_UNDER_VOICE = 0.2
MUSIC_ALONE = 0.42
VOICE_GAIN = 1.5


def data():
    text = (ROOT / 'src' / 'data.js').read_text(encoding='utf-8')
    return json.loads(text[text.index('{'):text.rindex('}') + 1])


def encode(name, audio_inputs, audio_filter, promo):
    command = ['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(promo['fps']), '-i', str(OUT / 'frames' / '%05d.jpg')]
    for path in audio_inputs:
        command += ['-i', str(path)]
    command += ['-filter_complex', audio_filter, '-map', '0:v', '-map', '[a]',
                '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
                '-c:a', 'aac', '-b:a', '192k', '-t', str(promo['duration']), str(OUT / name)]
    subprocess.run(command, check=True)
    print(OUT / name)


def main():
    promo = data()
    music = ROOT / 'assets' / 'audio' / 'music.wav'
    voices = [ROOT / 'assets' / 'audio' / scene['clip'] for scene in promo['scenes']]
    parts, labels = [], []
    for index, scene in enumerate(promo['scenes'], start=2):
        delay = int((scene['start'] + scene['voice_at']) * 1000)
        parts.append(f'[{index}:a]aresample=44100,pan=stereo|c0=c0|c1=c0,volume={VOICE_GAIN},adelay={delay}|{delay}[v{index}]')
        labels.append(f'[v{index}]')
    with_voice = (';'.join(parts) + f';[1:a]volume={MUSIC_UNDER_VOICE}[m];[m]' + ''.join(labels)
                  + f'amix=inputs={len(labels) + 1}:normalize=0,alimiter=limit=0.95[a]')
    encode('physical-os-promo.mp4', [music, *voices], with_voice, promo)
    encode('physical-os-promo-music-only.mp4', [music], f'[1:a]volume={MUSIC_ALONE}[a]', promo)


if __name__ == '__main__':
    main()
