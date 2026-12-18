import json
from pathlib import Path
import numpy as np
import cv2


def test_registered_layers():
    g = json.loads(Path("dist/grid.json").read_text())
    assert g["x"] == [-2.56, 2.76] and g["z"] == [-1.05, 5.5]
    assert cv2.imread("dist/grid.png").shape[:2] == (655, 532)
    for filename in ("laser", "video-points"):
        with Path(f"dist/{filename}.ply").open("rb") as file:
            head, data = file.read().split(b"end_header\n")
        if filename == "laser":
            p = np.frombuffer(
                data,
                dtype=[
                    ("pos", "f4", 3),
                    ("rgb", "u1", 3),
                    ("scan", "u1"),
                    ("sensor", "u1"),
                ],
            )
            site = json.loads(Path("dist/site.json").read_text())
            assert [int(np.count_nonzero(p["scan"] == i)) for i in (1, 2)] == [
                s["kept"] for s in site["scans"]
            ]
            pos = p["pos"]
        else:
            pos = np.loadtxt(data.splitlines())[:, :3]
        assert len(pos) > 1000 and f"element vertex {len(pos)}".encode() in head
        assert (
            pos[:, 0].min() >= -2.56
            and pos[:, 0].max() <= 2.76
            and pos[:, 2].max() <= 5.5
        )


def test_visible_objects_and_export():
    import csv

    site = json.loads(Path("dist/site.json").read_text())
    assert [obj["id"] for obj in site["objects"]] == ["A01", "A02", "A03", "A04", "A06"]
    with Path("dist/positions.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert [row["编号"] for row in rows] == [
        p["id"] for p in site["marks"] + site["objects"] + site["scans"]
    ]
