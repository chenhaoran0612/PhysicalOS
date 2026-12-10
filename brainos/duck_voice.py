"""The WonderDuck's voice lines as one file (issue #104 follow-up, docs/WONDERDUCK_REAL.md).

The training project says a short line as each skill starts (``narration/`` of ``~/code/wonderduck-rl``:
``narration.json`` plus one raw 16-bit mono PCM file per line). The kit carries them as ``voice.zip`` next to
the skill packages; the app sends that one file to a real duck, whose management layer plays a line of the
skill it is about to run through the robot's own player (``runtime/neuxmind_runtime/adapters/wonderduck.py``).

``voice.zip`` holds ``narration.json`` (``{"rate": 24000, "lines": {skill: [{"text", "file", "seconds"}]}}``)
and the PCM files it names, stored (not compressed), in a fixed order with fixed times, so the same lines
always make the same file.
"""
import json
import re
import zipfile
from pathlib import Path

FILE = 'voice.zip'
INDEX = 'narration.json'
RATE = 24000
NAME = re.compile(r'^[a-z][a-z0-9_]{0,39}$')               # a skill name
LINE_FILE = re.compile(r'^[a-z][a-z0-9_]{0,39}\.pcm$')     # a line's file
MAX_LINE_BYTES = 2 * 1024 * 1024                           # about 43 s at 24 kHz
MAX_TEXT = 200
MAX_LINES = 400
MAX_BYTES = 48 * 1024 * 1024
STAMP = (2026, 1, 1, 0, 0, 0)


def lines_of(index):
    """The lines of a ``narration.json`` that can be kept: ``{skill: [{"text", "file", "seconds"}]}``. Raises ValueError."""
    if not isinstance(index, dict) or not isinstance(index.get('lines'), dict):
        raise ValueError('narration.json 里没有 lines')
    rate = index.get('rate', RATE)
    if rate != RATE:
        raise ValueError(f'声音的采样率是 {rate}，机器人上的播放按 {RATE}')
    kept, count = {}, 0
    for skill, lines in sorted(index['lines'].items()):
        if not NAME.match(str(skill)) or not isinstance(lines, list):
            raise ValueError(f'技能名不对：{str(skill)[:40]}')
        rows = []
        for line in lines:
            if not isinstance(line, dict) or not LINE_FILE.match(str(line.get('file', ''))):
                raise ValueError(f'{skill} 的一句话没有可用的文件名')
            text = str(line.get('text') or '').strip()[:MAX_TEXT]
            seconds = line.get('seconds')
            rows.append({'text': text, 'file': line['file'],
                         'seconds': round(float(seconds), 2) if isinstance(seconds, (int, float)) else None})
        count += len(rows)
        if rows:
            kept[skill] = rows
    if count > MAX_LINES:
        raise ValueError(f'一共 {count} 句，超过 {MAX_LINES} 句')
    return kept


def pack(folder, out):
    """``folder/narration.json`` and its PCM files → the stored zip ``out``. Returns ``{"skills", "lines", "bytes"}``.
    Raises ValueError when a line's file is missing, too long or not whole samples."""
    folder, out = Path(folder), Path(out)
    lines = lines_of(json.loads((folder / INDEX).read_text(encoding='utf-8')))
    files, total = {}, 0
    for skill, rows in lines.items():
        for row in rows:
            path = folder / row['file']
            if path.is_symlink() or not path.is_file():
                raise ValueError(f'{skill} 的 {row["file"]} 不在')
            size = path.stat().st_size
            if size == 0 or size > MAX_LINE_BYTES or size % 2:
                raise ValueError(f'{row["file"]} 的大小不对（{size} 字节）')
            files[row['file']], total = path, total + size
    if total > MAX_BYTES:
        raise ValueError(f'声音一共 {total} 字节，超过 {MAX_BYTES}')
    part = out.with_name(out.name + '.part')
    with zipfile.ZipFile(part, 'w', zipfile.ZIP_STORED) as archive:
        archive.writestr(zipfile.ZipInfo(INDEX, STAMP),
                         json.dumps({'rate': RATE, 'lines': lines}, ensure_ascii=False, sort_keys=True, indent=1))
        for name in sorted(files):
            archive.writestr(zipfile.ZipInfo(name, STAMP), files[name].read_bytes())
    part.replace(out)
    return {'skills': len(lines), 'lines': sum(len(rows) for rows in lines.values()), 'bytes': out.stat().st_size}


def read(path):
    """The lines of a ``voice.zip``, checked: ``{skill: [...]}``. Raises ValueError (or OSError)."""
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES + 1024 * 1024:
        raise ValueError('没有可用的声音文件')
    try:
        with zipfile.ZipFile(path) as archive:
            lines = lines_of(json.loads(archive.read(INDEX)))
            names = set(archive.namelist())
    except (KeyError, zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('声音文件读不出来') from exc
    missing = [row['file'] for rows in lines.values() for row in rows if row['file'] not in names]
    if missing:
        raise ValueError(f'声音文件里少了 {missing[0]}')
    return lines
