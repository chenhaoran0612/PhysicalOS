"""Render two 12-second views of one scripted (not measured) inspection run."""

import argparse
import math
import os
from pathlib import Path
import subprocess

import mujoco as mj
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from factory import build

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts"
FPS = 24
SIZE = (1280, 720)
GREEN = (118, 248, 169)
CYAN = (80, 231, 241)
WHITE = (226, 239, 240)
GOLD = (255, 188, 76)
DARK = (8, 22, 29)


def unit(v):
    return v / np.linalg.norm(v)


def smooth(v):
    v = np.clip(v, 0.0, 1.0)
    return v * v * (3 - 2 * v)


def direction_quat(v):
    q = np.empty(4)
    mj.mju_quatZ2Vec(q, unit(v))
    return q


def view_quat(pos, target):
    back = unit(pos - target)
    right = unit(np.cross([0, 0, 1], back))
    up = np.cross(back, right)
    q = np.empty(4)
    mj.mju_mat2Quat(q, np.stack([right, up, back], axis=1).flatten())
    return q


class Plant:
    def __init__(self):
        self.model = mj.MjModel.from_xml_string(build())
        self.data = mj.MjData(self.model)
        self.render = mj.Renderer(self.model, SIZE[1], SIZE[0], max_geom=2000)
        yy, xx = np.mgrid[-1:1:720j, -1:1:1280j]
        mask = np.uint8(np.clip((xx * xx + 0.78 * yy * yy - 0.20) * 43, 0, 79))
        self.shade = Image.fromarray(mask)
        self.mocap = {
            self.model.body(i).name: self.model.body_mocapid[i]
            for i in range(self.model.nbody)
            if self.model.body_mocapid[i] >= 0
        }

    def pose(self, name, pos, q=None):
        i = self.mocap[name]
        self.data.mocap_pos[i] = pos
        if q is not None:
            self.data.mocap_quat[i] = q

    def link(self, name, a, b):
        self.pose(name, (a + b) / 2, direction_quat(b - a))

    def animate(self, t):
        # Output is a choreographed kinematic visualization with explicit sample states.
        p = smooth(t / 14.0)
        x = -4.5 + 7.70 * p
        a = t * 6.8
        strength = np.clip(4 * math.sin(math.pi * p), 0, 1)
        body = np.array([x, -1.64, 0.92 + 0.034 * math.sin(a * 2) * strength])
        self.pose("rover", body)
        for n in range(4):
            front = 1 if n < 2 else -1
            side = 1 if n % 2 else -1
            phase = a + (math.pi if n in (1, 2) else 0.0)
            hip = body + np.array([front * 0.48, side * 0.335, -0.055])
            foot = np.array(
                [
                    x + front * 0.5 + 0.26 * math.sin(phase) * strength,
                    -1.64 + side * 0.43,
                    0.091 + 0.15 * max(math.cos(phase), 0) * strength,
                ]
            )
            mid = (hip + foot) / 2
            v = unit(foot - hip)
            bend = unit(np.array([v[2], 0, -v[0]]))
            knee = mid + bend * math.sqrt(
                max(0.56**2 - np.linalg.norm(foot - hip) ** 2 / 4, 0)
            )
            self.link("thigh" + str(n), hip, knee)
            self.link("shin" + str(n), knee, foot)
            self.pose("joint" + str(n), knee)
            self.pose("toe" + str(n), foot)
        for name, bx in [("a", -2.8), ("b", 3.3)]:
            # B holds while the scanner samples the station, then releases.
            clock = (t if t < 14 else 14 + max(t - 18, 0)) if name == "b" else t
            phase = 0.87 * clock + (1 if name == "a" else 0)
            h = np.array([bx, 3.45, 0.89])
            theta = -1.45 + 0.63 * math.sin(phase)
            dir = np.array([math.cos(theta), math.sin(theta), 0])
            lift = 0.48 + 0.2 * math.sin(phase + 0.4)
            e = h + dir * 1.34 * math.sin(lift) + [0, 0, 1.34 * math.cos(lift)]
            elbow = 0.14 + 0.51 * math.sin(phase + 0.3)
            f = e + dir * 1.19 * math.cos(elbow) + [0, 0, -1.19 * math.sin(elbow)]
            tip = f + [0, 0, -0.45]
            for j, (a0, b0) in enumerate(((h, e), (e, f), (f, tip))):
                self.link(f"{name}link{j}", a0, b0)
                self.pose(f"{name}joint{j}", a0)
            self.pose(f"{name}tip", tip)
        for i in range(4):
            conveyor_t = t if t <= 14 else 14 + max(t - 18, 0)
            xx = -5.60 + ((i * 2.88 + 0.40 * conveyor_t) % 11.55)
            self.pose("parcel" + str(i), (xx, 2.12, 0.855))
        for name, on, dim, active in [
            ("tower165", "red", "dark", 14 <= t < 18),
            ("tower178", "lime", "dark", t >= 18),
        ]:
            self.model.geom_matid[self.model.geom(name).id] = self.model.mat(
                on if active else dim
            ).id
        return body

    def camera(self, seq, s, rover):
        x = rover[0]
        if seq == "tour":
            if s < 4.3:
                k = smooth(s / 4.3)
                pos = np.array([6.7 - 4 * k, -13.9 + 4.3 * k, 7.3 - 2.4 * k])
                target = np.array([-0.1 - 0.85 * k, 1.4 - 1.55 * k, 0.88])
            elif s < 8.4:
                k = smooth((s - 4.3) / 4.1)
                pos = np.array([x + 4.4 - 0.8 * k, -6.3 - 0.18 * k, 2.55 + 0.26 * k])
                target = np.array([x + 0.14, -0.98, 0.80])
            else:
                k = smooth((s - 8.4) / 3.6)
                pos = np.array([7.5 - 0.6 * k, -7.23 + 0.55 * k, 4.45 - 0.30 * k])
                target = np.array([2.73, -0.01, 1.0])
        elif s < 5.9:
            k = smooth(s / 6.0)
            pos = np.array([6.95 - 0.65 * k, -6.65 + 0.35 * k, 3.15 - 0.22 * k])
            target = np.array([3.33, -0.95, 0.96])
        else:
            k = smooth((s - 5.9) / 6.1)
            pos = np.array([7.50 + 1.56 * k, -6.1 - 2 * k, 4.0 + 1.3 * k])
            target = np.array([3.3, 0.4, 1.04])
        self.model.cam_pos[0] = pos
        self.model.cam_quat[0] = view_quat(pos, target)

    def pixel(self, p):
        d = p - self.data.cam_xpos[0]
        v = self.data.cam_xmat[0].reshape(3, 3).T @ d
        if v[2] > -0.02:
            return None
        f = SIZE[1] / (2 * math.tan(math.radians(self.model.cam_fovy[0] / 2)))
        return (int(SIZE[0] / 2 - f * v[0] / v[2]), int(SIZE[1] / 2 + f * v[1] / v[2]))

    def frame(self, seq, s):
        t = s if seq == "tour" else s + 12
        rover = self.animate(t)
        self.camera(seq, s, rover)
        mj.mj_forward(self.model, self.data)
        self.render.update_scene(self.data, camera="film")
        img = Image.fromarray(self.render.render())
        glow = (
            img.resize((320, 180))
            .point(lambda p: max(0, p - 154))
            .filter(ImageFilter.GaussianBlur(4))
            .resize(SIZE)
        )
        img = ImageChops.screen(img, glow)
        img = Image.composite(
            Image.new("RGB", SIZE, (5, 14, 22)), img, self.shade
        ).convert("RGBA")
        hud = Image.new("RGBA", SIZE)
        draw = ImageDraw.Draw(hud)
        self.overlays(draw, seq, t, rover)
        return Image.alpha_composite(img, hud).convert("RGB")

    def anchored(self, draw, world, label, c=CYAN, offset=(22, -34)):
        anchor = self.pixel(np.array(world))
        if not anchor:
            return
        x, y = anchor
        dx, dy = offset
        w = font(15).getlength(label) + 16
        a, b = x + dx, y + dy
        a = max(12, min(SIZE[0] - w - 12, a))
        b = max(80, min(SIZE[1] - 76, b))
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=c)
        draw.line([(x, y), (a, b), (a + 9, b)], fill=c, width=1)
        draw.rounded_rectangle(
            (a, b - 12, a + w, b + 12), 3, fill=(4, 17, 24, 215), outline=(*c, 155)
        )
        draw.text((a + 8, b), label, font=font(15), fill=c, anchor="lm")

    def overlays(self, d, seq, t, rover):
        # Route dots and sample rays project from the same 3D coordinates as the scene.
        for xx in np.arange(-4.5, 3.25, 0.22):
            p = self.pixel(np.array([xx, -1.64, 0.035]))
            if not p or xx > rover[0] - 0.64 and xx < rover[0] + 0.75:
                continue
            r = 2 if xx < rover[0] else 3
            d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=(*CYAN, 160))
        if seq == "tour" and t < 4.3:
            self.anchored(d, (0.25, 6.60, 3.88), "A1  /  立体仓储", WHITE, (5, -31))
            self.anchored(d, (3.35, 2.6, 2.30), "C2  /  包装线", CYAN, (-78, -56))
        if 14 <= t < 18:
            phase = (t - 14) / 4
            origin = self.pixel(rover + np.array([0.7, 0, 0.2]))
            edge = []
            for xx, z in ((1.8, 0.45), (1.8, 2.3), (4.6, 2.3), (4.6, 0.45)):
                edge.append(self.pixel(np.array([xx, -0.36, z])))
            if all(edge):
                d.polygon(edge, fill=(30, 233, 225, 24), outline=(79, 242, 238, 100))
            edge = [
                self.pixel(np.array([1.8 + 2.8 * phase, -0.36, z])) for z in (0.45, 2.3)
            ]
            if origin and all(edge):
                d.polygon(
                    [origin, *edge],
                    fill=(31, 235, 234, 95),
                    outline=(99, 248, 247, 160),
                )
        self.anchored(
            d, rover + [0.01, -0.28, 0.47], "Q-04  /  巡检四足", GOLD, (-112, -49)
        )
        if t >= 8.4:
            label = (
                "B2  /  进站"
                if t < 14
                else ("B2  /  扫描中" if t < 18 else "B2  /  已放行")
            )
            self.anchored(
                d, (4.68, -0.17, 2.92), label, GREEN if t >= 18 else CYAN, (-54, -40)
            )
        d.rounded_rectangle((26, 23, 272, 57), 5, fill=(4, 17, 24, 212))
        d.rounded_rectangle((1073, 23, 1254, 57), 5, fill=(4, 17, 24, 212))
        d.text(
            (1084, 40), "孪生演示  /  预设数据", font=font(16), fill=WHITE, anchor="lm"
        )
        d.rectangle((38, 35, 44, 44), fill=CYAN)
        d.text(
            (55, 40),
            "HALL 04   /   DIGITAL TWIN",
            font=font(15),
            fill=WHITE,
            anchor="lm",
        )
        status = (
            "01   工场总览"
            if t < 4.3
            else (
                "02   沿线巡检"
                if t < 14
                else ("03   在位扫描" if t < 18 else "04   产线放行")
            )
        )
        d.rounded_rectangle((26, 656, 360, 696), 6, fill=(4, 17, 24, 218))
        d.text(
            (39, 676),
            status,
            font=font(20),
            fill=GREEN if t >= 18 else WHITE,
            anchor="lm",
        )
        for j in range(4):
            col = CYAN if j < int(status[:2]) else (102, 123, 130)
            d.line([(324 + j * 8, 668), (324 + j * 8, 685)], fill=col, width=3)


_fonts = {}


def font(size):
    if size not in _fonts:
        _fonts[size] = ImageFont.truetype(
            os.environ.get(
                "TWIN_FONT", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
            ),
            size,
        )
    return _fonts[size]


def record(plant, seq):
    dest = OUT / f"twin-{seq}.mp4"
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1280x720",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(dest),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for i in range(12 * FPS):
            proc.stdin.write(plant.frame(seq, i / FPS).tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("video encode failed")
    print(dest, flush=True)


if __name__ == "__main__":
    opts = argparse.ArgumentParser()
    opts.add_argument("action", choices=["frames", "tour", "station"])
    arg = opts.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    plant = Plant()
    if arg.action == "frames":
        for seq, s, name in [
            ("tour", 1, "wide"),
            ("tour", 6, "track"),
            ("station", 4, "scan"),
            ("station", 9, "release"),
        ]:
            plant.frame(seq, s).save(OUT / f"twin-{name}.jpg", quality=91)
    else:
        record(plant, arg.action)
    plant.render.close()
