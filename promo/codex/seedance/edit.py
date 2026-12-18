"""Native post-production for the Seedance version of the 85-second promo."""

import argparse
from dataclasses import dataclass
from functools import lru_cache
import importlib.util
from pathlib import Path
import subprocess
import sys

import cv2
import numpy as np

from generate import PROMO, WORK

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("raster", Path(__file__).parents[1] / "native" / "render.py")
raster = importlib.util.module_from_spec(spec)
spec.loader.exec_module(raster)
FPS, WIDTH, HEIGHT = raster.FPS, raster.WIDTH, raster.HEIGHT
OUTPUT = PROMO / "out" / "agentos-physical-agent-seedance.mp4"
INTERPOLATE_SLOW_MOTION = False
PTM_REVEAL_SECONDS = 1.2
WHITE = (248, 246, 250)
SOFT = (221, 220, 232)
AMBER = (255, 185, 113)
NAVY = (11, 12, 30)
MINT = (178, 237, 220)


@dataclass(frozen=True)
class Shot:
    clip: str
    seconds: int
    first: float = 0.0
    last: float = 1.0


@dataclass(frozen=True)
class Beat:
    shots: tuple[Shot, ...]
    headline: str
    detail: tuple[str, ...] = ()
    style: str = "left"
    demo: bool = False

    @property
    def seconds(self):
        return sum(shot.seconds for shot in self.shots)


BEATS = (
    Beat((Shot("patrol", 4, .59, .85),), "让机器人，\n真正上岗。", style="hook", demo=True),
    Beat((Shot("chip", 5, 0, .43),), "AgentOS\nfor Physical Agent",
         ("为机器人而生的端侧 AI 大脑",), "product"),
    Beat((Shot("route", 3, .02, .27), Shot("patrol", 3, .02, .26)), "一张工单，\n直达现场。",
         ("企业任务 → 数字 Agent Worker", "→ 物理 Agent Worker", "1:1 智能孪生"), "twin", True),
    Beat((Shot("route", 4, .21, .54), Shot("patrol", 5, .22, .54)), "想得深，动得快。",
         style="system", demo=True),
    Beat((Shot("fleet", 6),), "一个大脑，多种本体。", ("四足 · 人形 · 机械臂 · 移动 · 清洁",),
         "upper", True),
    Beat((Shot("chip", 6, .46, .98),), "芯片中立，\n算力按任务配。",
         ("端侧算力参考设计",), "compute"),
    Beat((Shot("route", 6, .49, .99),), "断网，任务继续。",
         ("网络中断时，继续执行", "已具备条件的任务", "本地自主决策 · 实时响应 · 异常恢复"),
         demo=True),
    Beat((Shot("confirm", 8, .03, .92),), "推理更快，部署更轻。", ("神兽 PTM · 端侧多模型协同",),
         "ptm", True),
    Beat((Shot("cloud", 7, 0, .49),), "在云端，\n把任务练熟。",
         ("数据与仿真 → 多模型训练 → 验证 → 交付", "开放二次开发"), "engineering"),
    Beat((Shot("patrol", 2, .83, .98), Shot("cloud", 7, .51, .98)), "越干，越强。",
         ("任务轨迹与反馈回流", "RSI 递归自我改进 → 独立验证"), "return", True),
    Beat((Shot("ecosystem", 8),), "让物理智能走进更多岗位。",
         ("核心部件 → 软硬一体的端侧 AI 大脑 → 机器人本体与行业应用",), "upper", True),
    Beat((Shot("cloud", 2, .30, .47), Shot("confirm", 2, .41, .65), Shot("cloud", 3, .70, .92)),
         "", style="recap", demo=True),
    Beat((Shot("brand", 4),), "", style="brand"),
)
STARTS = tuple(sum(b.seconds for b in BEATS[:i]) for i in range(len(BEATS)))
DURATION = sum(b.seconds for b in BEATS)
assert STARTS == (0, 4, 9, 15, 24, 30, 36, 42, 50, 57, 66, 74, 81) and DURATION == 85


def width_of(text, size, weight):
    pixels, _ = raster.letterforms(text, size, WHITE, weight)
    return pixels.shape[1]


def text(frame, content, x, y, size=35, color=WHITE, align="left", max_width=1670, weight="bold"):
    if width_of(content, size, weight) > max_width:
        size = max(19, int(size * max_width / width_of(content, size, weight)))
    raster.label(frame, content, x, y, size, color, align, weight=weight)


@lru_cache(maxsize=10)
def darkening(style):
    y, x = np.mgrid[:HEIGHT // 4, :WIDTH // 4].astype(np.float32)
    x /= WIDTH / 4
    y /= HEIGHT / 4
    if style in ("upper", "ptm", "recap"):
        alpha = 0.10 + 0.58 * np.exp(-y * 7) + (0.47 if style == "ptm" else 0.25) * y ** 7
        if style == "recap":
            alpha += 0.16
    else:
        alpha = 0.12 + 0.62 * np.maximum(0, (1.03 - 1.43 * x)) ** 1.3 + 0.18 * y ** 5
    strength = cv2.resize(1 - np.clip(alpha, 0, 0.92), (WIDTH, HEIGHT))
    return cv2.merge((strength, strength, strength))


def plate(frame, x, y, w, h):
    crop = frame[y:y + h, x:x + w]
    neutral = np.empty_like(crop)
    neutral[:] = raster.bgr(NAVY)
    cv2.addWeighted(neutral, 0.88, crop, 0.12, 0, dst=crop)
    raster.line(frame, (x, y), (x + w, y), (106, 106, 142), 1)


def headlines(frame, headline, x, y, font_size, max_width):
    raster.line(frame, (x + 2, y - 31), (x + 78, y - 31), AMBER, 3)
    lines = headline.splitlines()
    for i, line in enumerate(lines):
        text(frame, line, x, y + i * round(font_size * 1.16), font_size,
             AMBER if len(lines) > 1 and i else WHITE, max_width=max_width)
    return y + round(font_size * 1.19) * len(lines) + 33


def cover(frame, beat, at):
    style = beat.style
    if style == "brand":
        frame[:] = raster.bgr(NAVY)
        raster.place_art(frame, "wordmark", WIDTH // 2, 390, 845, 112)
        text(frame, "星尘浩宇", 960, 477, 32, SOFT, "center")
        text(frame, "AgentOS for Physical Agent", 960, 555, 56, WHITE, "center")
        text(frame, "连接数字与物理世界的 AI 大脑", 960, 660, 38, SOFT, "center")
        return frame

    frame = cv2.multiply(frame, darkening(style), dtype=cv2.CV_8U)
    if beat.demo:
        raster.dot(frame, 116, 993, 4, AMBER)
        text(frame, "AI 生成场景演示", 132, 981, 25, SOFT, max_width=300, weight="regular")
    if style == "recap":
        labels = ("数字练脑。", "物理干活。", "持续进化。")
        index = 0 if at < 2 else 1 if at < 4 else 2
        text(frame, labels[index], 960, 412, 137, WHITE if index < 2 else AMBER, "center")
        return frame

    is_upper = style in ("upper", "ptm", "system")
    y = 104 if is_upper else 287 if style in ("hook", "product") else 187
    size = 111 if style in ("hook", "product") else 82
    next_y = headlines(frame, beat.headline, 110, y, size, 1650 if is_upper else 905)
    for i, line in enumerate(beat.detail):
        text(frame, line, 113, next_y + 54 * i, 37, AMBER if i == 0 else SOFT, max_width=1480 if is_upper else 905)

    if style == "system":
        if at < 4:
            rows = (("System 2", "AI 大脑 · 全局规划"),
                    ("System 1", "端侧 AI 大脑 · 任务决策"),
                    ("System 0", "本体 · 运动控制"))
            for i, (symbol, body) in enumerate(rows):
                yy = 550 + 119 * i
                plate(frame, 112, yy, 792, 99)
                text(frame, symbol, 138, yy + 26, 38, AMBER)
                text(frame, body, 377, yy + 26, 38, WHITE)
        else:
            plate(frame, 112, 621, 1696, 287)
            text(frame, "Physical Agent Harness 贯穿 L1–L5", 143, 654, 42, AMBER)
            labels = ("L1 本体适配", "L2 算力适配", "L3 端侧模型", "L4 Runtime", "L5 场景 Agent")
            for i, line in enumerate(labels):
                x = 290 + 330 * i
                raster.line(frame, (x - 118, 754), (x + 118, 754), (147, 139, 200), 2)
                text(frame, line, x, 790, 33, WHITE, "center", 295)
    elif style == "compute":
        for i, (tier, metric) in enumerate((("Lite", "6 TOPS"), ("Standard", "48 TOPS"),
                                           ("Pro", "最高 275 TOPS"))):
            yy = 547 + i * 112
            plate(frame, 111, yy, 746, 92)
            text(frame, tier, 141, yy + 25, 36)
            text(frame, metric, 819, yy + 22, 44, AMBER, "right")
    elif style == "ptm":
        text(frame, "阶段性验证", 1791, 122, 37, AMBER, "right")
        if at >= PTM_REVEAL_SECONDS:
            plate(frame, 111, 635, 1698, 315)
            for i, (metric, meaning) in enumerate((("3.14×", "模型推理加速"), ("−66%", "模型文件体积"),
                                                    ("−35%", "本地适配数据需求"))):
                if at < PTM_REVEAL_SECONDS + i * .18:
                    continue
                x = 390 + i * 570
                text(frame, metric, x, 661, 97, AMBER, "center")
                text(frame, meaning, x, 783, 35, WHITE, "center")
            text(frame, "对照基于公开 NoMaD 的 Full100 基线，数据仅统计本地真实场景适配数据。",
                 960, 879, 30, SOFT, "center")
    elif style == "engineering" and 2.1 <= at < 6.4:
        ui = raster.product_still("training", 710, 420)
        raster.media_window(frame, ui, 1090, 470, "产品界面 · 模型训练")
    elif style in ("twin", "return"):
        color = MINT if style == "return" else AMBER
        raster.route(frame, (120, 781), (742, 781), at * 0.34, color, reverse=style == "return")
    return frame


def duration_of(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
         "default=nw=1:nk=1", str(path)], check=True, text=True, capture_output=True,
    )
    return float(result.stdout)


def frames(shot, media):
    count = shot.seconds * FPS
    if shot.clip == "brand":
        empty = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        for _ in range(count):
            yield empty.copy()
        return
    path, source_seconds = media[shot.clip]
    first = source_seconds * shot.first
    span = source_seconds * (shot.last - shot.first)
    speed = shot.seconds / span
    fps_filter = f"fps={FPS}"
    if INTERPOLATE_SLOW_MOTION and speed > 1.32:
        fps_filter = (f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=obmc:me_mode=bidir:"
                      "me=hexbs:search_param=12:scd=fdiff")
    filters = (
        f"setpts={speed:.9f}*PTS,{fps_filter},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},tpad=stop_mode=clone:stop_duration=1,setsar=1"
    )
    command = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-filter_threads", "2",
               "-ss", f"{first:.6f}", "-t", f"{span:.6f}", "-i", str(path), "-an", "-vf", filters,
               "-frames:v", str(count), "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as decoder:
        for _ in range(count):
            data = decoder.stdout.read(WIDTH * HEIGHT * 3)
            if len(data) != WIDTH * HEIGHT * 3:
                raise RuntimeError(f"Decoded {shot.clip} has fewer frames than requested")
            yield np.frombuffer(data, dtype=np.uint8).reshape(HEIGHT, WIDTH, 3)
        if decoder.wait():
            raise subprocess.CalledProcessError(decoder.returncode, command)


def build_score():
    module_spec = importlib.util.spec_from_file_location("pulse", PROMO / "tools" / "music_pulse.py")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    module.AUDIO = WORK
    module.scene_starts = lambda: (STARTS, DURATION)
    module.main()
    return WORK / "music.wav"


def export():
    paths = {s.clip: WORK / f"{s.clip}.mp4" for b in BEATS for s in b.shots if s.clip != "brand"}
    missing = [name for name, path in paths.items() if not path.is_file()]
    if missing:
        raise SystemExit("Missing original Seedance clips: " + ", ".join(sorted(missing)))
    media = {name: (path, duration_of(path)) for name, path in paths.items()}
    staging = WORK / OUTPUT.name
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-video_size", f"{WIDTH}x{HEIGHT}",
        "-pixel_format", "bgr24", "-framerate", str(FPS), "-i", "pipe:0", "-i", str(build_score()),
        "-map", "0:v:0", "-map", "1:a:0", "-t", str(DURATION), "-c:v", "libx264", "-threads", "6",
        "-preset", "fast", "-crf", "16", "-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709",
        "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(staging),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        try:
            for beat, start in zip(BEATS, STARTS):
                print(f"Editing {start:02d}/{DURATION} s", flush=True)
                i = 0
                for shot in beat.shots:
                    for frame in frames(shot, media):
                        encoder.stdin.write(cover(frame, beat, i / FPS).tobytes())
                        i += 1
        except BaseException:
            encoder.kill()
            raise
        finally:
            encoder.stdin.close()
        if encoder.wait():
            raise subprocess.CalledProcessError(encoder.returncode, cmd)
    staging.replace(OUTPUT)
    print(OUTPUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check caption geometry without making a film")
    args = parser.parse_args()
    if args.check:
        base = raster.backdrop(0)
        for beat in BEATS:
            for at in (0, 3, min(5, beat.seconds - 0.01)):
                assert cover(base.copy(), beat, at).shape == (1080, 1920, 3)
        print("85-second timeline and overlay geometry validated.")
    else:
        export()


if __name__ == "__main__":
    main()
