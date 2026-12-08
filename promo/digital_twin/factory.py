"""Procedural, fictional inspection cell for the Physical AI OS exhibition reel."""

import xml.etree.ElementTree as ET
import numpy as np

COLORS = {
    "floor": "0.13 0.18 0.22",
    "wall": "0.19 0.25 0.29",
    "steel": "0.24 0.33 0.38",
    "slate": "0.095 0.14 0.17",
    "pale": "0.63 0.72 0.72",
    "white": "0.84 0.90 0.88",
    "dark": "0.045 0.063 0.075",
    "tire": "0.023 0.033 0.045",
    "gold": "0.98 0.48 0.065",
    "brass": "0.77 0.56 0.21",
    "orange": "0.97 0.24 0.04",
    "cargo": "0.24 0.42 0.47",
    "cyan": "0.02 0.88 0.92",
    "ice": "0.55 0.94 1",
    "lime": "0.39 0.96 0.48",
    "red": "1 0.21 0.08",
    "glass": "0.065 0.23 0.29",
    "rack": "0.46 0.22 0.11",
    "box": "0.18 0.27 0.30",
    "band": "0.39 0.36 0.26",
}


def fmt(a):
    return " ".join(f"{v:.5f}" for v in a)


def geom(parent, kind, pos, size, mat, **kw):
    return ET.SubElement(
        parent, "geom", type=kind, pos=fmt(pos), size=fmt(size), material=mat, **kw
    )


def box(parent, pos, size, mat, **kw):
    return geom(parent, "box", pos, size, mat, **kw)


def line(parent, a, b, radius, mat, kind="cylinder"):
    return ET.SubElement(
        parent, "geom", type=kind, fromto=fmt((*a, *b)), size=str(radius), material=mat
    )


def ball(parent, pos, radius, mat):
    return geom(parent, "sphere", pos, [radius], mat)


def body(parent, name, pos, moving=False):
    return ET.SubElement(
        parent, "body", name=name, pos=fmt(pos), **({"mocap": "true"} if moving else {})
    )


def lamp(parent, pos, direction, rgb, directional=False):
    ET.SubElement(
        parent,
        "light",
        pos=fmt(pos),
        dir=fmt(direction),
        diffuse=fmt(rgb),
        specular="0.1 0.13 0.14",
        castshadow="true" if directional else "false",
        type="directional" if directional else "point",
    )


def make_cargo(parent, pos, large=False):
    x, y, z = pos
    w, d, h = (0.66, 0.46, 0.42) if large else (0.40, 0.30, 0.26)
    box(parent, (x, y, z + h), (w, d, h), "box" if large else "cargo")
    for side in (-1, 1):
        box(
            parent,
            (x + side * 0.58 * w, y, z + h),
            (w * 0.055, d + 0.012, h + 0.015),
            "band" if large else "brass",
        )
    box(parent, (x, y - d - 0.012, z + h), (w * 0.22, 0.012, h * 0.27), "pale")


def rack(w, x, y):
    for xx in (x - 1.62, x + 1.62):
        for yy in (y - 0.57, y + 0.57):
            box(w, (xx, yy, 1.85), (0.067, 0.067, 1.85), "steel")
            box(w, (xx, yy, 0.23), (0.095, 0.095, 0.23), "gold")
    for z in (0.23, 1.72, 3.15):
        box(w, (x, y, z), (1.7, 0.63, 0.09), "dark")
        box(w, (x, y - 0.64, z), (1.7, 0.043, 0.083), "rack")
        for dx in (-0.8, 0.8):
            make_cargo(w, (x + dx, y, z + 0.1), True)
    for yy in (y - 0.57, y + 0.57):
        line(w, (x - 1.62, yy, 0.3), (x + 1.62, yy, 3.62), 0.025, "steel")


def conveyor(w):
    for lane in (1.7, 2.54):
        box(w, (0.4, lane, 0.72), (6.4, 0.07, 0.14), "pale")
        box(w, (0.4, lane, 0.81), (6.36, 0.082, 0.022), "brass")
    for x in np.arange(-5.85, 6.8, 0.30):
        line(w, (x, 1.74, 0.74), (x, 2.50, 0.74), 0.112, "steel")
    for x in (-5.4, -2.4, 0.6, 3.6, 6.2):
        for y in (1.79, 2.45):
            box(w, (x, y, 0.34), (0.09, 0.09, 0.34), "slate")


def robot(w):
    trunk = body(w, "rover", (0, 0, 1), True)
    box(trunk, (0, 0, 0.01), (0.68, 0.28, 0.205), "slate")
    box(trunk, (0.04, 0, 0.20), (0.60, 0.285, 0.08), "gold")
    for s in (-1, 1):
        box(trunk, (-0.10, s * 0.29, 0.045), (0.47, 0.033, 0.115), "gold")
        for x in (-0.24, -0.10, 0.04):
            box(
                trunk,
                (x, s * 0.327, 0.085),
                (0.027, 0.012, 0.06),
                "dark",
                euler="0 23 0",
            )
        box(trunk, (0.42, s * 0.327, 0.03), (0.105, 0.016, 0.05), "white")
    box(trunk, (0.63, 0, 0.06), (0.19, 0.265, 0.18), "gold", euler="0 -9 0")
    box(trunk, (0.805, 0, 0.08), (0.035, 0.231, 0.115), "dark")
    for s in (-1, 1):
        ball(trunk, (0.837, s * 0.135, 0.10), 0.038, "ice")
    for y in (-0.22, 0.22):
        line(trunk, (-0.62, y, 0.30), (-0.26, y, 0.30), 0.026, "steel")
        box(trunk, (0.60, y, 0.28), (0.068, 0.025, 0.018), "ice")
        for x in (-0.44, 0.26):
            ball(trunk, (x, y * 1.52, 0.09), 0.026, "steel")
    for x in (-0.42, -0.33, -0.24):
        box(trunk, (x, 0, 0.287), (0.021, 0.14, 0.008), "slate")
    geom(trunk, "cylinder", (-0.12, 0, 0.33), (0.145, 0.065), "dark")
    geom(trunk, "cylinder", (-0.12, 0, 0.39), (0.133, 0.025), "cyan")
    for n in range(4):
        for name, r, half_length, material in [
            ("thigh", 0.102, 0.285, "gold"),
            ("shin", 0.070, 0.29, "steel"),
        ]:
            limb = body(w, f"{name}{n}", (0, 0, 0), True)
            geom(limb, "capsule", (0, 0, 0), (r, half_length), material)
        for name, r, material in [("joint", 0.115, "slate"), ("toe", 0.094, "tire")]:
            limb = body(w, f"{name}{n}", (0, 0, 0), True)
            ball(limb, (0, 0, 0), r, material)


def arm(w, x, y, name):
    geom(w, "cylinder", (x, y, 0.22), (0.52, 0.22), "slate")
    geom(w, "cylinder", (x, y, 0.46), (0.44, 0.055), "gold")
    geom(w, "cylinder", (x, y, 0.68), (0.3, 0.21), "orange")
    for n, (r, half_length) in enumerate(((0.16, 0.68), (0.119, 0.60), (0.075, 0.22))):
        link = body(w, f"{name}link{n}", (0, 0, 0), True)
        geom(link, "capsule", (0, 0, 0), (r, half_length), "orange" if n < 2 else "dark")
        joint = body(w, f"{name}joint{n}", (0, 0, 0), True)
        ball(joint, (0, 0, 0), r * 1.3, "slate")
    tip = body(w, f"{name}tip", (0, 0, 0), True)
    for yy in (-0.085, 0.085):
        box(tip, (0, yy, -0.07), (0.055, 0.024, 0.085), "steel")


def build():
    root = ET.Element("mujoco", model="fictional inspection hall")
    ET.SubElement(root, "compiler", angle="degree")
    visual = ET.SubElement(root, "visual")
    ET.SubElement(visual, "global", offwidth="1280", offheight="720")
    ET.SubElement(visual, "quality", offsamples="4", shadowsize="2048")
    ET.SubElement(visual, "map", znear=".008", zfar="12", fogstart="2", fogend="8")
    ET.SubElement(visual, "rgba", fog=".043 .08 .105 1", haze=".065 .105 .13 1")
    ET.SubElement(
        visual,
        "headlight",
        ambient=".37 .38 .39",
        diffuse=".27 .29 .31",
        specular=".08 .08 .09",
    )
    asset = ET.SubElement(root, "asset")
    for name, rgb in COLORS.items():
        ET.SubElement(
            asset,
            "material",
            name=name,
            rgba=rgb + " 1",
            specular=".42",
            shininess=".5",
            emission=".68" if name in ("cyan", "ice", "lime", "red") else "0",
        )
    ET.SubElement(
        asset,
        "texture",
        type="skybox",
        builtin="gradient",
        rgb1=".045 .095 .135",
        rgb2=".22 .31 .36",
        width="256",
        height="256",
    )
    w = ET.SubElement(root, "worldbody")
    ET.SubElement(w, "camera", name="film", fovy="42", pos="8 -11 6")
    lamp(w, (-5, -8, 11), (0.45, 0.57, -1), (0.80, 0.74, 0.63), True)
    lamp(w, (4, 3, 7), (-0.3, -0.4, -1), (0.35, 0.51, 0.65), True)
    geom(w, "plane", (0, 0, 0), (30, 23, 0.15), "floor")
    # Loading bays finish the left boundary of the hall.
    for y in (-1, 3.2, 7.4):
        box(w, (-13.4, y, 2.8), (0.14, 2.1, 2.8), "wall")
        box(w, (-13.22, y, 1.65), (0.04, 1.67, 1.65), "slate")
        for z in np.arange(0.22, 3.32, 0.23):
            box(w, (-13.16, y, z), (0.015, 1.67, 0.022), "steel")
        box(w, (-13.1, y, 3.54), (0.075, 0.72, 0.036), "ice")
        for j in (-1, 1):
            box(w, (-12.7, y + j * 1.54, 0.5), (0.082, 0.082, 0.50), "gold")

    for x in range(-20, 21, 2):
        box(w, (x, 0, 0.003), (0.012, 15, 0.004), "slate")
    for y in range(-14, 15, 2):
        box(w, (0, y, 0.003), (21, 0.012, 0.004), "slate")
    for x in range(-16, 17, 4):
        box(w, (x, 10.5, 3.6), (0.15, 0.19, 3.6), "steel")
        box(w, (x, 10.5, 0.50), (0.21, 0.22, 0.50), "gold")
        box(w, (x, 10.7, 7.1), (0.19, 8, 0.11), "steel")
        line(w, (x, 10.5, 5.75), (x, 8.6, 7.05), 0.07, "steel")
        box(w, (x, 9.4, 6.92), (0.075, 1.15, 0.035), "ice")
    box(w, (0, 11.1, 3.4), (20, 0.16, 3.4), "wall")
    for xx in range(-18, 19, 3):
        box(w, (xx, 10.9, 4.3), (1.28, 0.04, 1.0), "glass")
        box(w, (xx, 10.82, 4.3), (0.025, 0.04, 1.0), "steel")
    for z in (2.65, 5.62, 5.87):
        line(w, (-20, 10.55, z), (20, 10.55, z), 0.08, "brass" if z < 3 else "steel")
    for x in (-11, -7, -3, 1, 5, 9, 13):
        rack(w, x, 6.6)
    conveyor(w)
    for x in (-7, -3, 1, 5, 9):
        box(w, (x, -0.48, 0.016), (1.65, 0.033, 0.01), "brass")
    for x in np.arange(-9, 8, 0.7):
        box(w, (x, -2.55, 0.018), (0.20, 0.022, 0.01), "cyan")
    for x in (1.72, 4.68):
        box(w, (x, -0.18, 1.46), (0.103, 0.13, 1.46), "slate")
        box(w, (x, -0.34, 1.46), (0.037, 0.02, 1.30), "cyan")
        box(w, (x, -0.18, 0.24), (0.21, 0.20, 0.24), "gold")
    box(w, (3.2, -0.18, 2.91), (1.60, 0.14, 0.13), "slate")
    box(w, (3.2, -0.34, 2.91), (1.35, 0.02, 0.026), "ice")
    # Point-of-use equipment: the amber/green tower lives on the inspection cabinet.
    box(w, (4.92, 0.49, 0.72), (0.46, 0.40, 0.72), "pale")
    box(w, (4.92, 0.065, 0.95), (0.28, 0.025, 0.20), "dark")
    for j in range(3):
        box(w, (4.75 + j * 0.15, 0.032, 0.94), (0.035, 0.014, 0.031), "cyan")
    for z, mat in ((1.53, "dark"), (1.65, "red"), (1.78, "lime")):
        geom(
            w,
            "cylinder",
            (4.92, 0.49, z),
            (0.08, 0.055),
            mat,
            name=f"tower{int(z*100)}",
        )
    for x in np.arange(1.7, 4.7, 0.29):
        box(w, (x, 0.12, 0.022), (0.07, 0.16, 0.012), "brass", euler="0 0 -32")
    for x in (-8, 8, 10):
        for y in (1.6, 2.8):
            make_cargo(w, (x, y, 0.02), True)
    for i in range(4):
        pallet = body(w, "parcel" + str(i), (0, 0, 0), True)
        make_cargo(pallet, (0, 0, 0))
    for name, x in [("a", -2.8), ("b", 3.3)]:
        arm(w, x, 3.45, name)
    robot(w)
    return ET.tostring(root, encoding="unicode")
