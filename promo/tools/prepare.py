"""Voice-over and timing data for the promo video.

Reads narration.json and scenes.json, speaks each scene, measures it, and writes src/data.js (scene
starts, subtitles, the live-stage frame times) for the page and the renderer.

Two voices: ``--engine edge`` (default) is Microsoft's online speech through the ``edge-tts`` package. It
sends the narration text to Microsoft and returns when each word is spoken, so subtitles are on time.
``--engine say`` is the macOS voice: nothing leaves the machine, subtitles are spread by character count.

Usage: python3 tools/prepare.py [--engine edge|say] [--voice zh-CN-XiaoxiaoNeural] [--rate +0%]
PROMO_VARIANT=tech works on the cut in tech/ (its own narration, scenes, voice.json, page and audio).
"""
import argparse
import asyncio
import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VARIANT = os.environ.get('PROMO_VARIANT', '')      # another cut of the film kept in its own folder, e.g. tech
TEXTS = ROOT / VARIANT if VARIANT else ROOT         # narration.json, scenes.json and an optional voice.json
PAGE = ROOT / (VARIANT or 'src')                    # index.html and the generated data.js
AUDIO = ROOT / 'assets' / (f'audio-{VARIANT}' if VARIANT else 'audio')
PAUSE_CHARS = 1.5          # a punctuation mark counts as this many characters of speech
MIN_PHRASE = 9             # shorter phrases are joined with the next one
MAX_PHRASE = 24
RETRIES, RETRY_WAIT = 6, 20
SPOKEN = {'NeuxMind': 'NewXMind'}   # written form -> what the voice is given: read as English "new x mind" in one go
NAME_TEMPO = 1.2                     # the name alone is played this much faster (the user: joined up and quicker)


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
    parts = [p for p in re.split(r'(?<=[，。；：？！])', text) if p]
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
    plain = lambda t: re.sub(r'[\s，。；：、？！]', '', t)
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


def quicken(clip, words, tempo=None):
    """Play the product name faster inside a spoken clip and move the later word times to match."""
    tempo = tempo or NAME_TEMPO
    names = [w for w in words if w['text'] in SPOKEN.values()]
    if not names or tempo == 1:
        return words
    cuts, parts, at = [], [], 0.0
    for index, word in enumerate(names):
        begin, end = word['at'], word['at'] + word['length']
        cuts.append(f'[0:a]atrim={at}:{begin},asetpts=PTS-STARTPTS[k{index}]')
        cuts.append(f'[0:a]atrim={begin}:{end},asetpts=PTS-STARTPTS,atempo={tempo}[n{index}]')
        parts += [f'[k{index}]', f'[n{index}]']
        at = end
    cuts.append(f'[0:a]atrim=start={at},asetpts=PTS-STARTPTS[rest]')
    graph = ';'.join(cuts) + ';' + ''.join(parts) + f'[rest]concat=n={len(parts) + 1}:v=0:a=1[a]'
    quick = clip.with_name(clip.stem + '-quick' + clip.suffix)
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', str(clip), '-filter_complex', graph, '-map', '[a]',
                    '-c:a', 'libmp3lame', '-b:a', '192k', str(quick)], check=True)
    quick.replace(clip)
    out, saved = [], 0.0
    for word in words:
        moved = {**word, 'at': word['at'] - saved}
        if word['text'] in SPOKEN.values():
            moved['length'] = word['length'] / tempo
            saved += word['length'] - moved['length']
        out.append(moved)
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
    chosen = json.loads((TEXTS / 'voice.json').read_text(encoding='utf-8')) if online and (TEXTS / 'voice.json').exists() else {}
    voice = opts.voice or chosen.get('voice') or ('zh-CN-XiaoxiaoNeural' if online else 'Tingting')
    rate = opts.rate or chosen.get('rate') or ('+0%' if online else '190')
    AUDIO.mkdir(parents=True, exist_ok=True)
    narration = {n['id']: n['text'] for n in json.loads((TEXTS / 'narration.json').read_text(encoding='utf-8'))}
    scenes, start = [], 0.0
    for scene in json.loads((TEXTS / 'scenes.json').read_text(encoding='utf-8')):
        text = spoken_form(narration[scene['id']])
        clip = AUDIO / f"{scene['id']}.{'mp3' if online else 'aiff'}"
        kept = AUDIO / f"{scene['id']}.words.json"        # a spoken clip is reused while its text, voice and rate stay the same
        said = {'text': text, 'voice': voice, 'rate': rate}
        saved = json.loads(kept.read_text(encoding='utf-8')) if online and kept.exists() and clip.exists() and clip.stat().st_size else {}
        words = saved.get('words', []) if {key: saved.get(key) for key in said} == said else []
        if not words:
            for old in AUDIO.glob(f"{scene['id']}.*"):
                old.unlink()
        if online and not words:
            for attempt in range(RETRIES):      # the service answers 429 when asked too often
                try:
                    words = quicken(clip, asyncio.run(speak_online(text, voice, rate, clip)))
                    kept.write_text(json.dumps({**said, 'words': words}, ensure_ascii=False), encoding='utf-8')
                    break
                except Exception as error:
                    if attempt == RETRIES - 1:
                        raise
                    print(f"{scene['id']}: {type(error).__name__}, waiting {RETRY_WAIT * (attempt + 1)}s")
                    time.sleep(RETRY_WAIT * (attempt + 1))
        elif not online:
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
    (PAGE / 'data.js').write_text('window.PROMO = ' + json.dumps(data, ensure_ascii=False, indent=1) + ';\n',
                                          encoding='utf-8')
    for scene in scenes:
        print(f"{scene['id']:8} start {scene['start']:6.1f}  length {scene['duration']:5.1f}  voice {scene['voice']:5.1f}")
        for line in scene['subtitles']:      # seconds into the scene: what the pictures are timed against
            print(f"    {line['from'] - scene['start']:5.1f}  {line['text']}")
    print('total', start)


if __name__ == '__main__':
    main()
