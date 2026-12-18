"""Preserve the surveyed origin when trimming the reference data to the enclosure."""

import csv
import json
import re
from pathlib import Path
import numpy as np
import cv2
import mapgrid as grid

SOURCE = Path(__file__).resolve().parents[1] / "inputs/layers"
OUT = SOURCE.parents[1] / "dist"
X = (-2.56, 2.76)
Z = (-1.05, 5.5)


def load(name):
    return json.loads((SOURCE / name).read_text())


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2))


def crop_cloud(name, binary):
    header, buf = (SOURCE / name).read_bytes().split(b"end_header\n", 1)
    if binary:
        rows = np.frombuffer(
            buf,
            dtype=[
                ("xyz", "<f4", 3),
                ("rgb", "u1", 3),
                ("scan", "u1"),
                ("sensor", "u1"),
            ],
        )
        xyz = rows["xyz"]
    else:
        rows = np.asarray(buf.splitlines())
        xyz = np.loadtxt(rows)[:, :3]
    x, y, z = xyz.T
    mask = (
        (x >= X[0])
        & (x <= X[1])
        & (z >= 0.074 * x - 1.27)
        & (z <= Z[1])
        & (y >= -0.035)
        & (y <= 3.13)
    )
    kept = rows[mask]
    header = re.sub(
        b"element vertex [0-9]+", f"element vertex {len(kept)}".encode(), header
    )
    data = kept.tobytes() if binary else b"\n".join(kept) + b"\n"
    (OUT / name).write_bytes(header + b"end_header\n" + data)
    return kept


def draw():
    g = load("grid.json")
    cells = grid.load_cells(grid.SENSORS / "grid.npz")
    xy = grid.transform(cells.xy, (g["dx"], g["dy"], g["yawDeg"]))
    mask = ((xy >= [Z[0], X[0]]) & (xy < [Z[1], X[1]])).all(axis=1)
    image = grid.render(xy[mask], cells.height[mask], g["yawDeg"])
    left, top = np.rint(grid.pixels(np.array([[Z[0], X[0]]]))[0]).astype(int)
    right, bottom = np.rint(grid.pixels(np.array([[Z[1], X[1]]]))[0]).astype(int)
    region = image[top:bottom, left:right]
    if not cv2.imwrite(str(OUT / "grid.png"), region):
        raise OSError("Cannot save main area")
    save(
        "grid.json",
        dict(
            g,
            x=X,
            z=Z,
            visible=int(mask.sum()),
            width=int(right - left),
            height=int(bottom - top),
        ),
    )


def write_positions(site):
    columns = [
        "编号",
        "名称",
        "前向 X (m)",
        "左向 Y (m)",
        "偏航 (°)",
        "依据",
        "传感器采样 UTC",
    ]
    with (OUT / "positions.csv").open("w", newline="", encoding="utf-8-sig") as f:
        rows = csv.writer(f)
        rows.writerow(columns)
        for p in site["marks"] + site["objects"] + site["scans"]:
            heading = round(float(np.rad2deg(p["yaw"])), 2) if "yaw" in p else ""
            rows.writerow(
                [
                    p["id"],
                    p["name"],
                    round(p["z"], 4),
                    round(p["x"], 4),
                    heading,
                    p["basis"],
                    p.get("stamp", ""),
                ]
            )


def main():
    draw()
    a = crop_cloud("laser.ply", True)
    v = crop_cloud("video-points.ply", False)
    site = load("site.json")
    scans = [
        dict(s, kept=int(np.count_nonzero(a["scan"] == i)))
        for i, s in enumerate(site["scans"], 1)
    ]
    objects = [item for item in site["objects"] if item["id"] != "A05"]
    current = dict(
        site, objects=objects, scans=scans, videoCount=len(v), bounds=dict(x=X, z=Z)
    )
    save("site.json", current)
    write_positions(current)
    print(len(a), len(v), [s["kept"] for s in scans])


if __name__ == "__main__":
    main()
