"""The WonderDuck says a short line as a skill starts (issue #104 follow-up, docs/WONDERDUCK_REAL.md).

The lines come from the console as one file, ``voice/voice.zip`` (``brainos/duck_voice.py``), with its
checksum in ``voice/index.json``; a zip whose checksum is not the listed one is not played. Each line is raw
16-bit mono PCM at 24 kHz and goes out through the robot's own player (``[audio] player`` of robotd.toml,
the vendor's ``audio-output.py``): it switches the amplifier on while it plays and lets one player at a time
use the speaker, so these lines and the robot's own prompt sounds never talk over each other.

Sound is never a reason for a skill to fail: without the file, without a player, or when the player
cannot be started, the skill runs without speaking and ``status()`` says why.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import subprocess
import threading
import time
import zipfile
from pathlib import Path

PLAYER_ENV = "NEUXMIND_WONDERDUCK_PLAYER"
PLAYER_PLACE = "~/wonderduck/scripts/audio-output.py"
DEVICE = "plughw:aic3104"
RATE = 24000
FILE, INDEX, LINES = "voice.zip", "index.json", "narration.json"
# From starting the player to sound out of the speaker: 0.71-0.75 s measured on the duck on 2026-12-02 (player
# start and amplifier switch-on). A move waits this long after its line starts, so voice and motion begin together.
SPEECH_LAG_S = 0.7
LINE_FINISH_MAX_S = 6.0            # the longest a new line waits for the one still playing
MAX_ZIP_BYTES = 50 * 1024 * 1024
LINE_FILE = re.compile(r"^[a-z][a-z0-9_]{0,39}\.pcm$")
PLAYER_LINE = re.compile(r'^\s*player\s*=\s*"([^"]+)"\s*$')


def find_player(toml: Path) -> str | None:
    """The robot's player: the environment, else ``[audio] player`` of robotd.toml, else its usual place."""
    named = os.environ.get(PLAYER_ENV)
    if named:
        return named
    section = ""
    try:
        for line in toml.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("["):
                section = stripped
            elif section == "[audio]" and PLAYER_LINE.match(line):
                return PLAYER_LINE.match(line).group(1)
    except OSError:
        pass
    place = os.path.expanduser(PLAYER_PLACE)
    return place if os.path.isfile(place) else None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class Voice:
    """One line at a time: a new one stops the one still playing."""

    def __init__(self, folder: Path, player: str | None):
        self.folder, self.player = folder / "voice", player
        self.error = ""
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._last: dict[str, str] = {}
        self._loaded: tuple | None = None          # ((mtime, size) of zip and index, lines)

    # ------------------------------------------------------------------------- the lines
    def lines(self) -> dict:
        """``{skill: [{"text", "file"}]}`` of the delivered file, checked against its index; {} without one."""
        zip_path, index_path = self.folder / FILE, self.folder / INDEX
        try:
            key = tuple((p.stat().st_mtime_ns, p.stat().st_size) for p in (zip_path, index_path))
        except OSError:
            self.error = "" if not self.folder.exists() else "声音文件还没有送到"
            return {}
        if self._loaded is not None and self._loaded[0] == key:
            return self._loaded[1]
        lines = self._read(zip_path, index_path)
        self._loaded = (key, lines)
        return lines

    def _read(self, zip_path: Path, index_path: Path) -> dict:
        try:
            listed = json.loads(index_path.read_text(encoding="utf-8")).get("sha256")
            if zip_path.is_symlink() or zip_path.stat().st_size > MAX_ZIP_BYTES or _sha256(zip_path) != listed:
                self.error = "声音文件和清单上登记的不是同一份，不播放"
                return {}
            with zipfile.ZipFile(zip_path) as archive:
                index, names = json.loads(archive.read(LINES)), set(archive.namelist())
            if index.get("rate", RATE) != RATE:
                raise ValueError("rate")
            lines = {str(skill): [{"text": str(row.get("text") or ""), "file": row["file"]} for row in rows
                                  if isinstance(row, dict) and LINE_FILE.match(str(row.get("file", ""))) and row["file"] in names]
                     for skill, rows in (index.get("lines") or {}).items() if isinstance(rows, list)}
        except (OSError, ValueError, KeyError, AttributeError, zipfile.BadZipFile) as exc:
            self.error = f"声音文件读不出来：{type(exc).__name__}"
            return {}
        self.error = ""
        return {skill: rows for skill, rows in lines.items() if rows}

    def has(self, skill: str) -> bool:
        if not self.lines().get(skill):
            return False
        if not self.player or not os.path.isfile(self.player):
            self.error = "播放没有开始：找不到机器人的播放程序"
            return False
        return True

    def count(self) -> int:
        return sum(len(rows) for rows in self.lines().values())

    # ------------------------------------------------------------------------- playing
    def _command(self) -> list[str]:
        head = [self.player] if os.access(self.player, os.X_OK) else ["/usr/bin/python3", self.player]
        return head + ["-q", "-D", DEVICE, "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1"]

    def start(self, skill: str) -> dict | None:
        """Start a line of ``skill`` (not the one said last time when there is a choice); None when nothing was started."""
        rows = self.lines().get(skill) or []
        if not rows or not self.player:
            return None
        choices = [row for row in rows if row["file"] != self._last.get(skill)] or rows
        line = random.choice(choices)
        try:
            with zipfile.ZipFile(self.folder / FILE) as archive:
                data = archive.read(line["file"])
            process = subprocess.Popen(self._command(), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, start_new_session=True)
        except (OSError, KeyError, zipfile.BadZipFile) as exc:
            self.error = f"播放没有开始：{type(exc).__name__}"
            return None
        self._replace(process)
        threading.Thread(target=self._feed, args=(process, data), name="nx-wonderduck-voice", daemon=True).start()
        self._last[skill], self.error = line["file"], ""
        return line

    @staticmethod
    def _feed(process: subprocess.Popen, data: bytes) -> None:
        try:
            process.stdin.write(data)
            process.stdin.close()
        except (OSError, ValueError):
            pass
        process.wait()                       # reaped here, whether it ended by itself or was stopped

    def _replace(self, process: subprocess.Popen | None) -> None:
        with self._lock:
            old, self._process = self._process, process
        if old is not None and old.poll() is None:
            old.terminate()                  # the player switches the amplifier off on SIGTERM

    def busy(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def wait(self, seconds: float, cancelled: threading.Event | None = None) -> None:
        """Until the line playing has ended, at most ``seconds``; returns early when ``cancelled`` is set."""
        end = time.monotonic() + seconds
        while self.busy() and time.monotonic() < end:
            if cancelled is not None and cancelled.is_set():
                return
            time.sleep(0.02)

    def stop(self) -> None:
        self._replace(None)
