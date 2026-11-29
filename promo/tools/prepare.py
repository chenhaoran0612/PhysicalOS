"""Voice-over and timing data for the promo video.

Reads narration.json and scenes.json, speaks each scene, measures it, and writes src/data.js (scene
starts, subtitles, the live-stage frame times) for the page and the renderer.

Two voices: ``--engine edge`` (default) is Microsoft's online speech through the ``edge-tts`` package. It
sends the narration text to Microsoft and returns when each word is spoken, so subtitles are on time.
``--engine say`` is the macOS voice: nothing leaves the machine, subtitles are spread by character count.

Usage: python3 tools/prepare.py [--engine edge|say] [--voice zh-CN-XiaoxiaoNeural] [--rate +0%]
"""
import argparse
import asyncio
import json
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIO = ROOT / 'assets' / 'audio'
PAUSE_CHARS = 1.5          # a punctuation mark counts as this many characters of speech
MIN_PHRASE = 9             # shorter phrases are joined with the next one
MAX_PHRASE = 24
RETRIES, RETRY_WAIT = 6, 20
SPOKEN = {'NeuxMind': 'New X Mind'}   # written form -> what the voice is given, so the name is read in three parts


def spoken_form(text):
    for written, said in SPOKEN.items():
        text = text.replace(written, said)
    return text


def written_form(text):
    for written, said in SPOKEN.items():
        text = text.replace(said, written)
    return text


def duration(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def phrases(text):
    """Split a narration into subtitle phrases, each with its weight in speaking time."""
    parts = [p for p in re.split(r'(?<=[，。；：])', text) if p]
    merged = []
    for part in parts:
        joinable = merged and len(merged[-1]) < MIN_PHRASE and len(merged[-1]) + len(part) <= MAX_PHRASE
        if joinable and not merged[-1].endswith('。'):
            merged[-1] += part
        else:
            merged.append(part)
    weigh = lambda p: len(re.sub(r'[，。；：、]', '', p)) + PAUSE_CHARS * len(re.findall(r'[，。；：、]', p))
    return [(p, weigh(p)) for p in merged]


def subtitles(text, begin, length):
    items = phrases(text)
    total = sum(w for _, w in items)
    at, out = begin, []
    for phrase, weight in items:
        span = length * weight / total
        out.append({'from': round(at, 3), 'to': round(at + span, 3), 'text': phrase.rstrip('，；：')})
        at += span
    return out


def spoken_subtitles(text, begin, words):
    """Subtitles from the moments the voice reached each word (seconds from the start of the clip)."""
    plain = lambda t: re.sub(r'[\s，。；：、]', '', t)
    marks, said = [], 0                      # (characters said before this word, when it starts, when it ends)
    for word in words:
        marks.append((said, word['at'], word['at'] + word['length']))
        said += len(plain(word['text']))
    out, done = [], 0
    for phrase, _ in phrases(text):
        size = len(plain(phrase))
        inside = [m for m in marks if done <= m[0] < done + size] or [marks[-1]]
        out.append({'from': round(begin + inside[0][1], 3), 'to': round(begin + inside[-1][2], 3), 'text': phrase.rstrip('，；：')})
        done += size
    for now, after in zip(out, out[1:]):     # a line stays until the next one starts
        now['to'] = max(now['to'], round(after['from'] - 0.05, 3))
    return out


async def speak_online(text, voice, rate, clip):
    import edge_tts
    words = []
    with open(clip, 'wb') as audio:
        async for chunk in edge_tts.Communicate(text, voice, rate=rate, boundary='WordBoundary').stream():
            if chunk['type'] == 'audio':
                audio.write(chunk['data'])
            elif chunk['type'] == 'WordBoundary':
                words.append({'text': chunk['text'], 'at': chunk['offset'] / 1e7, 'length': chunk['duration'] / 1e7})
    return words


def main():
    args = argparse.ArgumentParser()
    args.add_argument('--engine', choices=('edge', 'say'), default='edge')
    args.add_argument('--voice')
    args.add_argument('--rate')
    opts = args.parse_args()
    online = opts.engine == 'edge'
    voice = opts.voice or ('zh-CN-XiaoxiaoNeural' if online else 'Tingting')
    rate = opts.rate or ('+0%' if online else '190')
    AUDIO.mkdir(parents=True, exist_ok=True)
    narration = {n['id']: n['text'] for n in json.loads((ROOT / 'narration.json').read_text(encoding='utf-8'))}
    scenes, start = [], 0.0
    for scene in json.loads((ROOT / 'scenes.json').read_text(encoding='utf-8')):
        text = spoken_form(narration[scene['id']])
        for old in AUDIO.glob(f"{scene['id']}.*"):
            old.unlink()
        clip = AUDIO / f"{scene['id']}.{'mp3' if online else 'aiff'}"
        words = []
        if online:
            for attempt in range(RETRIES):      # the service answers 429 when asked too often
                try:
                    words = asyncio.run(speak_online(text, voice, rate, clip))
                    break
                except Exception as error:
                    if attempt == RETRIES - 1:
                        raise
                    print(f"{scene['id']}: {type(error).__name__}, waiting {RETRY_WAIT * (attempt + 1)}s")
                    time.sleep(RETRY_WAIT * (attempt + 1))
        else:
            subprocess.run(['say', '-v', voice, '-r', rate, '-o', str(clip), text], check=True)
        spoken = duration(clip)
        if scene['voice_at'] + spoken > scene['duration'] - 0.3:
            raise SystemExit(f"{scene['id']}: the voice ({spoken:.1f}s) does not fit the scene ({scene['duration']}s)")
        begin = start + scene['voice_at']
        lines = spoken_subtitles(text, begin, words) if words else subtitles(text, begin, spoken)
        lines = [{**line, 'text': written_form(line['text'])} for line in lines]
        scenes.append({**scene, 'start': start, 'voice': spoken, 'clip': clip.name, 'subtitles': lines})
        start += scene['duration']
    times = [int(line.split()[1]) / 1000 for line in (ROOT / 'assets' / 'duck' / 'times.txt').read_text().splitlines()]
    data = {'fps': 30, 'duration': start, 'scenes': scenes, 'duck': {'times': times}}
    (ROOT / 'src' / 'data.js').write_text('window.PROMO = ' + json.dumps(data, ensure_ascii=False, indent=1) + ';\n',
                                          encoding='utf-8')
    for scene in scenes:
        print(f"{scene['id']:8} start {scene['start']:6.1f}  length {scene['duration']:5.1f}  voice {scene['voice']:5.1f}")
        for line in scene['subtitles']:      # seconds into the scene: what the pictures are timed against
            print(f"    {line['from'] - scene['start']:5.1f}  {line['text']}")
    print('total', start)


if __name__ == '__main__':
    main()
