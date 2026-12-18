"""Native raster compositor for the AgentOS for Physical Agent film."""

import argparse
from bisect import bisect_right
from functools import lru_cache
import importlib.util
import math
from pathlib import Path
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROMO = Path(__file__).resolve().parents[2]
WORK = PROMO / "out" / "codex" / "native"
OUTPUT = PROMO / "out" / "agentos-physical-agent-codex.mp4"
WIDTH, HEIGHT, FPS = 1920, 1080, 30

INK = (12, 8, 16)
PANEL = (38, 25, 37)
WHITE = (248, 245, 252)
MUTED = (207, 196, 209)
IRIS = (241, 167, 188)
ORANGE = (255, 176, 115)
MINT = (172, 232, 221)
FONT_DIR = Path("/System/Library/Fonts")
cv2.setNumThreads(2)


def bgr(rgb):
    return tuple(reversed(rgb))


def shade(rgb, opacity):
    return tuple(round(channel * opacity) for channel in rgb)


def smooth(value):
    value = min(1, max(0, value))
    return value * value * (3 - 2 * value)


def enter(t, delay=0, length=0.55):
    return smooth((t - delay) / length)


def line(frame, a, b, color, width=1):
    cv2.line(frame, tuple(map(round, a)), tuple(map(round, b)), bgr(color), width, cv2.LINE_AA)


def box(frame, x, y, w, h, fill, edge=None):
    a, b = (round(x), round(y)), (round(x + w), round(y + h))
    cv2.rectangle(frame, a, b, bgr(fill), -1)
    if edge:
        cv2.rectangle(frame, a, b, bgr(edge), 1, cv2.LINE_AA)


def dot(frame, x, y, radius, color):
    cv2.circle(frame, (round(x), round(y)), radius, bgr(color), -1, cv2.LINE_AA)


def polygon(frame, points, fill, edge=None):
    vertices = np.asarray(points, dtype=np.int32)
    cv2.fillConvexPoly(frame, vertices, bgr(fill), cv2.LINE_AA)
    if edge:
        cv2.polylines(frame, [vertices], True, bgr(edge), 1, cv2.LINE_AA)


def paste(frame, pixels, xy, alpha=None, opacity=1):
    x, y = map(round, xy)
    h, w = pixels.shape[:2]
    if x < 0 or y < 0 or x + w > WIDTH or y + h > HEIGHT:
        raise ValueError(f"Layer outside frame at {(x, y, w, h)}")
    target = frame[y:y + h, x:x + w]
    if alpha is None:
        cv2.addWeighted(pixels, opacity, target, 1 - opacity, 0, dst=target)
        return
    mask = alpha if opacity == 1 else alpha * opacity
    target[:] = cv2.add(cv2.multiply(pixels, mask, dtype=cv2.CV_32F),
                        cv2.multiply(target, 1 - mask, dtype=cv2.CV_32F),
                        dtype=cv2.CV_8U)


@lru_cache(maxsize=192)
def font(size, latin, weight):
    if latin:
        filename = "Arial Bold.ttf" if weight == "bold" else "Arial.ttf"
        return ImageFont.truetype(str(FONT_DIR / "Supplemental" / filename), size)
    variant = "Medium" if weight == "bold" else "Light"
    return ImageFont.truetype(str(FONT_DIR / f"STHeiti {variant}.ttc"), size, index=0)


@lru_cache(maxsize=256)
def letterforms(text, size, color, weight):
    face = font(size, text.isascii(), weight)
    left, top, right, bottom = face.getbbox(text)
    image = Image.new("L", (right - left + 6, bottom - top + 6))
    ImageDraw.Draw(image).text((3 - left, 3 - top), text, font=face, fill=255)
    plane = np.asarray(image, dtype=np.float32) / 255
    pixels = np.empty((*plane.shape, 3), dtype=np.uint8)
    pixels[:] = bgr(color)
    return pixels, cv2.merge((plane, plane, plane))


def label(frame, text, x, y, size, color=WHITE, align="left", opacity=1, weight="bold"):
    if opacity <= 0:
        return
    pixels, alpha = letterforms(text, size, color, weight)
    w = pixels.shape[1]
    if align == "center":
        x -= w / 2
    elif align == "right":
        x -= w
    paste(frame, pixels, (x, y), alpha, opacity)


def reveal(frame, text, x, y, size, t, color=WHITE, align="left", delay=0, weight="bold"):
    amount = enter(t, delay)
    label(frame, text, x, y + (1 - amount) * 16, size, color, align, amount, weight)


@lru_cache(maxsize=18)
def field(cx, cy, tint):
    yy, xx = np.mgrid[:HEIGHT // 2, :WIDTH // 2].astype(np.float32)
    xx /= WIDTH / 2
    yy /= HEIGHT / 2
    halo = np.exp(-((xx - cx) ** 2 * 6 + (yy - cy) ** 2 * 6))
    vignette = np.clip(1.12 - (xx - 0.5) ** 2 - (yy - 0.45) ** 2, 0.45, 1)
    grain = np.random.default_rng(31).normal(0, 0.72, xx.shape)
    plane = np.stack([(base + halo * light) * vignette + grain
                      for base, light in zip(bgr(INK), bgr(tint))], axis=2)
    return cv2.resize(np.clip(plane, 0, 255).astype(np.uint8), (WIDTH, HEIGHT),
                      interpolation=cv2.INTER_LINEAR)


def backdrop(t, focus=(0.7, 0.52), tint=(36, 14, 59)):
    frame = field(*focus, tint).copy()
    for index in range(23):
        x = (index * 463 + t * (6 + index % 8)) % WIDTH
        y = (index * 173 + 127) % HEIGHT
        strength = 0.20 + 0.24 * (1 + math.sin(t * 1.7 + index))
        dot(frame, x, y, 1 + index % 2, shade(IRIS, strength))
    return frame


def circuit(frame, t, x, y, strength=1):
    for i in range(26):
        side = -1 if i % 2 else 1
        row = i // 2
        a = (x + side * (95 + row * 9), y - 216 + row * 32)
        b = (a[0] + side * (125 + 42 * (row % 3)), a[1])
        c = (b[0] + side * (95 + 19 * (row % 4)), b[1] + (row - 6) * 13)
        d = (c[0] + side * (180 + 35 * (row % 3)), c[1])
        ink = shade(IRIS, strength * (0.13 + 0.06 * (row % 3)))
        for start, end in ((a, b), (b, c), (c, d)):
            line(frame, start, end, ink, 1 + (i % 4 == 0))
        dot(frame, *d, 4, ink)
        phase = (t * (0.37 + 0.02 * (row % 4)) + row * 0.19) % 1
        glow = shade(ORANGE if row % 4 == 0 else IRIS, strength * 0.85)
        dot(frame, c[0] + (d[0] - c[0]) * phase, c[1], 2, glow)


def chip(frame, t, center, size=1):
    cx, cy = center
    height = 26 * size

    def project(x, y, z=0):
        return cx + size * (x - 0.54 * y), cy + size * (0.27 * x + 0.51 * y) - z

    def surface(distance, z, top, edge, sides):
        corners = [project(x, y, z) for x, y in
                   ((-distance, -distance), (distance, -distance),
                    (distance, distance), (-distance, distance))]
        for i, j, color in ((1, 2, sides[0]), (2, 3, sides[1])):
            a, b = corners[i], corners[j]
            polygon(frame, [a, b, (b[0], b[1] + height), (a[0], a[1] + height)], color, edge)
        polygon(frame, corners, top, edge)
        return corners

    for n in range(-10, 11):
        step = n * 17
        live = (n + int(t * 7)) % 9 in (0, 1)
        for a, b in ((project(step, 218), project(step, 289)),
                     (project(218, step), project(289, step)),
                     (project(-218, step), project(-289, step)),
                     (project(step, -218), project(step, -289))):
            line(frame, a, b, ORANGE if live else (93, 60, 113), max(1, round(2 * size)))
    surface(221, 0, (41, 25, 61), (115, 77, 137), ((49, 23, 69), (81, 43, 103)))
    surface(182, height * 0.9, (63, 39, 87), (173, 116, 187), ((57, 32, 80), (97, 56, 115)))
    corners = surface(134, height * 1.9, (83, 47, 95), (228, 158, 200),
                      ((70, 34, 96), (132, 70, 138)))
    for i in range(11):
        d = -116 + i * 23
        line(frame, project(d, -117, height * 1.9), project(d, 117, height * 1.9),
             (112, 62, 120))
        line(frame, project(-117, d, height * 1.9), project(117, d, height * 1.9),
             (107, 60, 119))
    for i in range(3):
        travel = (t * 0.55 + i / 3) % 1
        x = (travel - 0.5) * 235
        line(frame, project(x, -118, height * 1.9), project(x, 118, height * 1.9),
             shade(ORANGE, (0.6, 0.37, 0.27)[i]), max(1, round(1.5 * size)))
    line(frame, corners[0], corners[1], (243, 185, 214), 2)


def route(frame, a, b, phase, color=IRIS, reverse=False):
    line(frame, a, b, shade(color, 0.36), 2)
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    tangent = (dx / length, dy / length)
    if reverse:
        tangent = (-tangent[0], -tangent[1])
    for part in range(3):
        p = (phase + part / 3) % 1
        p = 1 - p if reverse else p
        x, y = a[0] + dx * p, a[1] + dy * p
        line(frame, (x - 21 * tangent[0], y - 21 * tangent[1]), (x, y), shade(color, 0.6), 2)
        dot(frame, x, y, 3, color)


@lru_cache(maxsize=24)
def artwork(name, width, height):
    if name == "wordmark":
        path = PROMO / "brand" / "neuxmind-ai.png"
    elif name == "arm":
        path = PROMO / "assets" / "robots" / "unitree-z1.webp"
    else:
        path = PROMO / "codex" / "media" / f"{name}.png"
    with Image.open(path) as source:
        image = source.convert("RGBA")
        if name == "arm":
            rgba = np.asarray(image).copy()
            floor = np.min(rgba[:, :, :3], axis=2)
            rgba[:, :, 3] = np.minimum(rgba[:, :, 3], np.clip((248.0 - floor) * 8, 0, 255))
            image = Image.fromarray(rgba)
        image = image.crop(image.getchannel("A").getbbox())
        image.thumbnail((width, height), Image.Resampling.LANCZOS)
        rgba = np.asarray(image)
    rgb = cv2.cvtColor(rgba[:, :, :3], cv2.COLOR_RGB2BGR)
    alpha = rgba[:, :, 3].astype(np.float32) / 255
    return rgb, cv2.merge((alpha, alpha, alpha))


def place_art(frame, name, x, y, w, h, opacity=1):
    pixels, alpha = artwork(name, w, h)
    paste(frame, pixels, (x - pixels.shape[1] / 2, y - pixels.shape[0] / 2), alpha, opacity)


def crop_fill(source, width, height):
    h, w = source.shape[:2]
    scale = min(w / width, h / height)
    cw, ch = round(width * scale), round(height * scale)
    x, y = (w - cw) // 2, (h - ch) // 2
    return cv2.resize(source[y:y + ch, x:x + cw], (width, height), interpolation=cv2.INTER_LINEAR)


@lru_cache(maxsize=16)
def product_still(name, width, height):
    path = PROMO / "codex" / "media" / f"{name}.jpg"
    source = cv2.imread(str(path))
    if source is None:
        raise FileNotFoundError(path)
    return crop_fill(source, width, height)


@lru_cache(maxsize=1)
def simulation_clock():
    timing = PROMO / "assets" / "duck" / "times.txt"
    return tuple((int(at) / 1000, int(frame)) for frame, at in
                 (row.split() for row in timing.read_text().splitlines()))


@lru_cache(maxsize=3)
def simulation_still(index, width, height):
    path = PROMO / "assets" / "duck" / f"{index:04d}.jpg"
    source = cv2.imread(str(path))
    if source is None:
        raise FileNotFoundError(path)
    return crop_fill(source[35:775, 25:1025], width, height)


def simulation(t, width, height):
    records = simulation_clock()
    index = max(0, bisect_right(records, (t, math.inf)) - 1)
    return simulation_still(records[index][1], width, height)


def media_window(frame, media, x, y, text, opacity=1):
    h, w = media.shape[:2]
    box(frame, x - 1, y - 1, w + 2, h + 50, shade(PANEL, opacity), shade(IRIS, 0.49 * opacity))
    paste(frame, media, (x, y), opacity=opacity)
    dot(frame, x + 25, y + h + 24, 4, shade(ORANGE, opacity))
    label(frame, text, x + 46, y + h + 13, 23, MUTED, opacity=opacity, weight="regular")


def heading(frame, text, t, y=110, size=76):
    reveal(frame, text, 112, y, size, t)
    line(frame, (115, y - 30), (188, y - 30), shade(ORANGE, enter(t)), 3)


def opening(t):
    frame = backdrop(t, (0.73, 0.48), (60, 18, 65))
    x, y = 1360 - 38 * t, 617
    circuit(frame, t, x, y, 0.86)
    chip(frame, t, (x, y + 8 * math.sin(t)), 1.68 + t * 0.065)
    matte = np.linspace(0.30, 1.0, WIDTH, dtype=np.float32)
    frame = cv2.multiply(frame, np.broadcast_to(matte[None, :, None], frame.shape), dtype=cv2.CV_8U)
    reveal(frame, "准备好，", 118, 312, 113, t)
    reveal(frame, "让机器人", 118, 449, 113, t, delay=0.28)
    reveal(frame, "真正上岗了吗？", 118, 586, 113, t, ORANGE, delay=0.50)
    return frame


def product(t):
    frame = backdrop(t, (0.50, 0.38), (57, 16, 73))
    circuit(frame, t, 960, 346, 0.75)
    chip(frame, t, (960, 355 + 7 * math.sin(t * 1.5)), 0.63)
    reveal(frame, "AgentOS", 960, 527, 150, t, align="center")
    reveal(frame, "for Physical Agent", 960, 700, 60, t, ORANGE, "center", 0.2)
    reveal(frame, "NeuxMind.AI 星尘浩宇", 960, 831, 34, t, MUTED, "center", 0.5)
    return frame


def twin(t):
    frame = backdrop(t, (0.56, 0.62), (28, 22, 62))
    heading(frame, "为机器人而生的端侧 AI 大脑：", t, size=77)
    reveal(frame, "感知、决策、执行，本地完成", 112, 232, 54, t, ORANGE, delay=0.1)
    items = (
        (112, "企业任务", "任务拆解与派遣"),
        (700, "数字 Agent Worker", "云端智能孪生体"),
        (1288, "物理 Agent Worker", "端侧部署并执行"),
    )
    for index, (x, title, detail) in enumerate(items):
        amount = enter(t, 0.36 + index * 0.44)
        y = round(439 + (1 - amount) * 32)
        color = ORANGE if index == 2 else IRIS
        box(frame, x, y, 520, 255, shade(PANEL, amount), shade(color, amount * 0.56))
        line(frame, (x, y), (x + 520, y), shade(color, amount * 0.96), 3)
        label(frame, title, x + 32, y + 65, 46, WHITE, opacity=amount)
        label(frame, detail, x + 33, y + 147, 31, MUTED, opacity=amount)
    if t > 1.4:
        route(frame, (632, 565), (700, 565), t * 0.50)
        route(frame, (1220, 565), (1288, 565), t * 0.52, ORANGE)
    if t > 1.7:
        route(frame, (960, 744), (1548, 744), t * 0.35, MINT, reverse=True)
        line(frame, (960, 695), (960, 744), shade(MINT, 0.4), 2)
        line(frame, (1548, 695), (1548, 744), shade(MINT, 0.4), 2)
    reveal(frame, "1:1 智能孪生", 1254, 785, 37, t, MINT, "center", 1.8)
    reveal(frame, "数字侧的任务规划与技能编排，延伸到物理智能体。", 112, 911, 33, t,
           MUTED, delay=2.0, weight="regular")
    return frame


def architecture(t):
    frame = backdrop(t, (0.7, 0.53), (38, 16, 56))
    heading(frame, "让机器人更聪明", t, size=86)
    reveal(frame, "端侧物理模型 ｜ 多模态感知 ｜ 任务推理", 112, 228, 33, t, ORANGE)
    if t < 4.35:
        items = (
            ("System 2", "慢思考", "AI 大脑 · 任务理解与全局规划"),
            ("System 1", "快思考", "端侧 AI 大脑 · 任务决策与技能编排"),
            ("System 0", "运动反射", "机器人本体 · 底层运动控制"),
        )
        for index, (system, title, detail) in enumerate(items):
            amount = enter(t, 0.23 + index * 0.29, 0.42)
            y = 360 + index * 176
            tone = ORANGE if index == 1 else IRIS
            box(frame, 112, y, 1696, 140, shade(PANEL, amount), shade(tone, amount * 0.48))
            box(frame, 112, y, 5, 140, shade(tone, amount))
            label(frame, system, 155, y + 45, 49, tone, opacity=amount)
            label(frame, title, 480, y + 44, 48, WHITE, opacity=amount)
            label(frame, detail, 785, y + 55, 37, MUTED, opacity=amount, weight="regular")
    else:
        items = (
            ("L5", "专用场景 Agent", "巡检 · 清洁 · 配送 · 操作"),
            ("L4", "Agent Runtime", "任务与技能编排 · 安全控制"),
            ("L3", "端侧物理模型", "多模态感知 · 任务推理"),
            ("L2", "跨算力架构", "芯片中立 · 异构算力适配"),
            ("L1", "跨本体适配", "统一接口 · 多协议适配"),
        )
        for index, (layer, title, detail) in enumerate(items):
            amount = enter(t - 4.35, index * 0.12, 0.38)
            y = 325 + index * 112
            box(frame, 112, y, 1232, 96, shade(PANEL, amount), shade(IRIS, 0.36 * amount))
            label(frame, layer, 146, y + 26, 40, ORANGE, opacity=amount)
            label(frame, title, 270, y + 28, 35, WHITE, opacity=amount)
            label(frame, detail, 700, y + 32, 31, MUTED, opacity=amount, weight="regular")
        amount = enter(t - 4.35, 0.37)
        line(frame, (1370, 326), (1400, 326), shade(ORANGE, amount), 2)
        line(frame, (1400, 326), (1400, 869), shade(ORANGE, amount), 2)
        line(frame, (1370, 869), (1400, 869), shade(ORANGE, amount), 2)
        label(frame, "Physical Agent", 1436, 502, 42, ORANGE, opacity=amount)
        label(frame, "Harness", 1436, 557, 49, ORANGE, opacity=amount)
        label(frame, "贯穿 L1–L5", 1436, 637, 34, MUTED, opacity=amount)
    return frame


def bodies(t):
    frame = backdrop(t, (0.52, 0.66), (43, 24, 72))
    heading(frame, "一个大脑，适配多种本体", t, size=86)
    x0, gap = 286, 337
    route(frame, (x0, 753), (x0 + 4 * gap, 753), t * 0.3, IRIS)
    items = (("quad", "四足"), ("humanoid", "人形"), ("arm", "机械臂"),
             ("mobile", "移动"), ("cleaning", "清洁"))
    for i, (name, title) in enumerate(items):
        amount = enter(t, i * 0.23 + 0.3, 0.7)
        x = x0 + i * gap
        y = 520 + (1 - amount) * 55 + 8 * math.sin(t * 1.3 + i * 0.95)
        for radius in (145, 119, 88):
            cv2.ellipse(frame, (x, 688), (radius, round(radius * 0.23)), 0, 0, 360,
                        bgr(shade(IRIS, 0.29 * amount)), 1, cv2.LINE_AA)
        line(frame, (x, 723), (x, 753), shade(ORANGE, amount * 0.65), 2)
        dot(frame, x, 753, 6, shade(ORANGE, amount))
        place_art(frame, name, x, y + (54 if name == "cleaning" else 0), 300, 354, amount)
        label(frame, title, x, 814, 45, WHITE, "center", amount)
    return frame


def compute(t):
    frame = backdrop(t, (0.75, 0.57), (65, 22, 74))
    circuit(frame, t, 1430, 594, 0.88)
    chip(frame, t, (1410 + 22 * math.sin(t * 0.5), 595), 1.19 + t * 0.026)
    heading(frame, "芯片中立，算力按需选", t, size=80)
    reveal(frame, "端侧算力参考设计", 112, 234, 35, t, MUTED)
    rows = (("Lite", "6 TOPS"), ("Standard", "48 TOPS"), ("Pro", "最高 275 TOPS"))
    for i, (tier, figure) in enumerate(rows):
        amount = enter(t, 0.4 + i * 0.34)
        y = 367 + 153 * i
        box(frame, 113, y, 719, 122, shade(PANEL, amount), shade(IRIS, 0.50 * amount))
        label(frame, tier, 147, y + 35, 45, WHITE, opacity=amount)
        label(frame, figure, 793, y + 30, 55, ORANGE, "right", amount)
    return frame


def offline(t):
    frame = backdrop(t, (0.70, 0.55), (26, 24, 58))
    heading(frame, "弱网、断网，照常执行", t, size=84)
    media_window(frame, simulation(7.4 + t * 0.84, 1000, 600), 808, 290, "仿真实录", enter(t, 0.24))
    for i, text in enumerate(("本地自主决策", "实时任务响应", "异常恢复")):
        y = 342 + i * 112
        amount = enter(t, 0.26 + i * 0.28)
        dot(frame, 124, y + 20, 6, shade(ORANGE, amount))
        label(frame, text, 151, y, 45, WHITE, opacity=amount)
    reveal(frame, "网络中断时，继续执行", 112, 742, 33, t, MINT, delay=1.2)
    reveal(frame, "已具备条件的任务。", 112, 794, 33, t, MINT, delay=1.3)
    return frame


def ptm(t):
    frame = backdrop(t, (0.53, 0.57), (52, 20, 66))
    heading(frame, "更快，更小，更省数据", t, size=88)
    reveal(frame, "神兽 PTM 物理任务模型", 112, 237, 43, t, WHITE)
    amount = enter(t, 0.28)
    box(frame, 1487, 125, 320, 67, shade((63, 33, 46), amount), shade(ORANGE, amount * 0.85))
    label(frame, "阶段性验证", 1647, 142, 34, ORANGE, "center", amount)
    for i, (figure, title) in enumerate((("3.14×", "模型推理加速"), ("−66%", "模型文件体积"),
                                       ("−35%", "本地适配数据需求"))):
        x = 112 + i * 577
        amount = enter(t, 0.45 + i * 0.22, 0.64)
        box(frame, x, 355, 542, 331, shade(PANEL, amount), shade(IRIS, amount * 0.53))
        line(frame, (x, 355), (x + 542, 355), shade(ORANGE, amount), 3)
        label(frame, figure, x + 271, 424 + 24 * (1 - amount), 116, ORANGE, "center", amount)
        label(frame, title, x + 271, 588, 40, WHITE, "center", amount)
    reveal(frame, "端侧多模型协同", 112, 762, 38, t, WHITE)
    for i, title in enumerate(("导航", "操作", "交互", "检测")):
        x = 520 + i * 330
        amount = enter(t, 1.18 + i * 0.2)
        box(frame, x, 749, 286, 67, shade((45, 31, 52), amount), shade(IRIS, amount * 0.52))
        label(frame, title, x + 143, 766, 32, IRIS, "center", amount)
    reveal(frame, "与基于公开 NoMaD 的 Full100 基线对比。数据仅统计本地真实场景适配数据。",
           112, 916, 29, t, MUTED, delay=1.45, weight="regular")
    return frame


def engineering(t):
    frame = backdrop(t, (0.68, 0.55), (37, 16, 57))
    heading(frame, "从开发到交付，", t, size=75)
    reveal(frame, "一条路走通", 112, 208, 75, t, ORANGE, delay=0.13)
    reveal(frame, "云端 Physical Agent 工程平台", 112, 346, 35, t, MUTED)
    assets = (("datasets", "数据与仿真"), ("training", "模型训练"),
              ("simulation", "验证"), ("delivery", "交付"))
    for i, (name, title) in enumerate(assets):
        x = 729 + i % 2 * 554
        y = 132 + i // 2 * 386
        amount = enter(t, 0.23 + i * 0.29, 0.63)
        media_window(frame, product_still(name, 524, 310), x, y + 25 * (1 - amount), title, amount)
        reveal(frame, title, 150, 455 + i * 85, 39, t, delay=0.25 + i * 0.29)
        dot(frame, 124, 474 + i * 85, 5, shade(ORANGE, amount))
    return frame


def evolution(t):
    frame = backdrop(t, (0.52, 0.60), (33, 19, 60))
    heading(frame, "越用，越强", t, size=96)
    reveal(frame, "真实数据回流 ｜ 递归自我改进", 112, 232, 42, t, ORANGE)
    left = enter(t, 0.32)
    right = enter(t, 0.65)
    media_window(frame, product_still("record", 710, 368), 112, 358, "云端训练与验证", left)
    media_window(frame, simulation(11.2 + t * 0.75, 710, 368), 1097, 358, "端侧执行 · 仿真实录", right)
    if t > 0.8:
        route(frame, (823, 543), (1096, 543), t * 0.29, ORANGE)
        label(frame, "模型下发", 960, 487, 33, ORANGE, "center", right)
    if t > 1.25:
        route(frame, (467, 840), (1452, 840), t * 0.30, MINT, reverse=True)
        line(frame, (467, 776), (467, 840), shade(MINT, 0.4), 2)
        line(frame, (1452, 776), (1452, 840), shade(MINT, 0.4), 2)
    reveal(frame, "任务轨迹与反馈回流云端，驱动 RSI 递归自我改进。",
           960, 887, 36, t, MINT, "center", 1.28, weight="regular")
    return frame


def ecosystem(t):
    frame = backdrop(t, (0.53, 0.59), (55, 20, 59))
    heading(frame, "云端练脑，端侧干活", t, size=90)
    reveal(frame, "以端侧 AI 大脑为核心，连接硬件与行业应用", 112, 236, 38, t, MUTED)
    groups = (
        (112, "上游关键部件", ("感知与计算", "动力与能源", "运动与执行"), IRIS),
        (700, "端侧 AI 大脑", ("物理任务模型", "Agent Runtime", "Physical Agent Harness"), ORANGE),
        (1288, "下游本体与场景", ("商用清洁", "智能巡检", "工业操作"), IRIS),
    )
    for i, (x, title, items, tone) in enumerate(groups):
        amount = enter(t, 0.36 + i * 0.39)
        box(frame, x, 378, 520, 431, shade(PANEL, amount), shade(tone, amount * 0.67))
        line(frame, (x, 378), (x + 520, 378), shade(tone, amount), 3)
        label(frame, title, x + 34, 427, 53, tone, opacity=amount)
        for j, text in enumerate(items):
            y = 530 + j * 77
            line(frame, (x + 37, y - 13), (x + 483, y - 13), shade(tone, amount * 0.32))
            label(frame, text, x + 34, y + 8, 37, WHITE, opacity=amount, weight="regular")
    if t > 1.18:
        route(frame, (632, 593), (700, 593), t * 0.40)
        route(frame, (1220, 593), (1288, 593), t * 0.40, ORANGE)
    reveal(frame, "软硬一体 · 跨本体复用", 960, 878, 40, t, ORANGE, "center", 1.45)
    return frame


def positioning(t):
    frame = backdrop(t, (0.50, 0.77), (45, 16, 68))
    cx, cy = 960, 771
    for i in range(-12, 13):
        line(frame, (cx, cy), (cx + i * 189, HEIGHT), shade(IRIS, 0.36), 2)
    for i in range(10):
        progress = (t * 0.28 + i / 10) % 1
        y = cy + (HEIGHT - cy) * progress ** 2
        line(frame, (0, y), (WIDTH, y), shade(IRIS, 0.09 + progress * 0.28))
    for offset in range(-24, 25):
        strength = 0.88 * math.exp(-abs(offset) / 8) * enter(t, 0.25)
        line(frame, (cx + offset, cy), (cx + offset, 685), shade(IRIS, strength))
    reveal(frame, "AgentOS for Physical Agent", 960, 246, 51, t, WHITE, "center")
    reveal(frame, "下一代 Physical Agent 技术栈", 960, 378, 88, t, ORANGE, "center", 0.2)
    reveal(frame, "One Brain, Many Bodies  |  Work Everywhere", 960, 543, 40, t, MUTED, "center", 0.5)
    return frame


def closing(t):
    frame = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
    frame[:] = bgr(INK)
    place_art(frame, "wordmark", 960, 525, 893, 112, enter(t, 0.10, 0.88))
    return frame


TIMELINE = (
    (0, opening), (5, product), (10, twin), (17, architecture), (27, bodies),
    (33, compute), (39, offline), (45, ptm), (53, engineering), (59, evolution),
    (67, ecosystem), (76, positioning), (81, closing),
)
STARTS = tuple(start for start, _ in TIMELINE)
DURATION = 85


def frame_at(at):
    scene_index = bisect_right(STARTS, at) - 1
    start, scene = TIMELINE[scene_index]
    local = at - start
    frame = scene(local)
    if scene_index == 0 or scene_index == len(TIMELINE) - 1:
        gain = 0.18 + 0.82 * enter(local, length=0.6) if scene_index == 0 else 1
    else:
        gain = 0.78 + 0.22 * enter(local, length=0.24)
    return cv2.convertScaleAbs(frame, alpha=gain) if gain < 1 else frame


def music():
    spec = importlib.util.spec_from_file_location("promo_music", PROMO / "tools" / "music_pulse.py")
    score = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(score)
    score.AUDIO = WORK
    score.scene_starts = lambda: (STARTS, DURATION)
    score.main()
    return WORK / "music.wav"


def export():
    staged = WORK / OUTPUT.name
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-video_size", f"{WIDTH}x{HEIGHT}", "-pixel_format", "bgr24",
        "-framerate", str(FPS), "-i", "pipe:0", "-i", str(music()),
        "-map", "0:v:0", "-map", "1:a:0", "-t", str(DURATION),
        "-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-threads", "6",
        "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac",
        "-b:a", "192k", "-movflags", "+faststart", str(staged),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        try:
            for i in range(DURATION * FPS):
                if i % (5 * FPS) == 0:
                    print(f"Rendering {i / FPS:02.0f}/{DURATION} s", flush=True)
                encoder.stdin.write(frame_at(i / FPS).tobytes())
        except BaseException:
            encoder.kill()
            raise
        finally:
            encoder.stdin.close()
        if encoder.wait():
            raise subprocess.CalledProcessError(encoder.returncode, command)
    staged.replace(OUTPUT)
    print(OUTPUT, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stills", action="store_true", help="Render the visual review sheet and stills")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if args.stills:
        moments = (2.6, 7.7, 13.9, 20.0, 24.5, 30.1, 36.4, 42.5, 49.4, 56.8, 64.0, 72.2, 78.6, 83.0)
        sheet = Image.new("RGB", (1920, 5 * 385), INK)
        for order, at in enumerate(moments):
            frame = frame_at(at)
            cv2.imwrite(str(WORK / f"review-{at:04.1f}.jpg"), frame)
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            image.thumbnail((640, 360), Image.Resampling.LANCZOS)
            x, y = (order % 3) * 640, (order // 3) * 385
            sheet.paste(image, (x, y))
            ImageDraw.Draw(sheet).text((x + 11, y + 363), f"{at:04.1f} s", fill=WHITE)
        sheet.save(WORK / "review.jpg", quality=94)
    else:
        export()


if __name__ == "__main__":
    main()
