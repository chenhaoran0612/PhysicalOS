"""Place the stored L2U obstacle grid into the taught metric frame, without inpainting."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import minimize
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
SENSORS = ROOT / "inputs" / "sensors"
OUT = ROOT / "dist"
WIDTH, HEIGHT = 1020, 675
REFERENCE = Path.home() / "code/wonderduck-rl/docs/l2u-site/site-map-20261215-v2.png"
STEP = 0.05
SCANS = {"airy": "S1", "pose2": "S2"}


def body_poses():
    samples = {s["id"]: s for s in json.loads((OUT / "site.json").read_text())["scans"]}
    poses = {}
    for name, key in SCANS.items():
        row = samples[key]
        pose = [row["z"], row["x"], float(np.rad2deg(row["yaw"])), row["height"]]
        if not np.isfinite(pose).all() or pose[3] <= 0:
            raise ValueError("Invalid scan pose")
        poses[name] = pose
    return poses


COLORS = [
    (25, 197, 204, 163),
    (21, 161, 254, 194),
    (255, 171, 38, 210),
    (248, 79, 83, 218),
]
BREAKS = [0.37, 0.62, 0.9]


@dataclass(frozen=True)
class Grid:
    xy: np.ndarray
    height: np.ndarray
    count: np.ndarray
    utc: str


def load_cells(path):
    with np.load(path, allow_pickle=False) as g:
        if not set("ox oy wall i j n h".split()).issubset(g.files):
            raise ValueError("Incomplete L2U grid")
        idx = np.column_stack((g["i"], g["j"]))
        if not np.issubdtype(idx.dtype, np.integer) or np.any(
            (idx < 0) | (idx >= 1200)
        ):
            raise ValueError("Outside the 60 m grid")
        xy = np.array([g["ox"], g["oy"]]) + (idx + 0.5) * STEP
        height, count = g["h"], g["n"]
        if (
            height.shape != (len(idx),)
            or height.shape != count.shape
            or not np.isfinite(xy).all()
            or not np.isfinite(height).all()
            or (height < 0).any()
            or not (count > 0).all()
        ):
            raise ValueError("Invalid obstacle data")
        utc = datetime.fromtimestamp(g["wall"].item(), timezone.utc).isoformat()
        return Grid(xy, height, count, utc)


def pixels(xy):
    """Dog X grows down the overlay, dog Y grows to the right."""
    return (np.asarray(xy)[:, ::-1] + [3.85, 1.05]) * 100


def rotation(deg):
    a = np.deg2rad(deg)
    return np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])


def transform(xy, pose):
    dx, dy, deg = pose
    if not np.isfinite(pose).all():
        raise ValueError("Non-finite SE(2) transform")
    return xy @ rotation(deg).T + [dx, dy]


def obstacle_points(name):
    rig = json.loads((SENSORS / "airy.json").read_text())
    with np.load(SENSORS / (name + ".npz"), allow_pickle=False) as scan:
        up = np.array(json.loads(scan["meta"].item())["imu"])
        level = Rotation.align_vectors([0, 0, 1], up / np.linalg.norm(up))[0]
        p = np.vstack(
            [
                level.apply(
                    Rotation.from_euler("xyz", ex["rpy"]).apply(scan[key]) + ex["xyz"]
                )
                for key, ex in rig.items()
            ]
        )
    prior = body_poses()[name]
    x, y = transform(p[:, :2], prior[:3]).T
    z = p[:, 2] + prior[3]
    ok = (x > -1.3) & (x < 5.4) & (y > -2.9) & (y < 2.7) & (z > 0.20) & (z < 1.4)
    if ok.sum() < 50:
        raise ValueError("Insufficient scan support")
    voxels = np.unique((np.c_[x, y, z][ok] / [0.03, 0.03, 0.10]).round(), axis=0)
    return voxels[:, :2] * 0.03


def fit_scan(grid, name):
    points = obstacle_points(name)
    tree = cKDTree(grid.xy[(grid.count > 1) & (grid.height > 0.18)])

    def residual(pose):
        delta = (points - pose[:2]) @ rotation(pose[2])
        d = tree.query(delta)[0]
        return np.mean(np.log1p((d / 0.1) ** 2))

    out = minimize(
        residual,
        [-0.2, 0.1, 7.0],
        method="Powell",
        bounds=[(-0.62, 0.46), (-0.4, 0.4), (-4, 16)],
        options={"ftol": 1e-5},
    )
    if not out.success or not np.isfinite(out.x).all():
        raise ValueError("Grid fit failed")
    return out.x


def register(grid):
    return np.mean([fit_scan(grid, k) for k in SCANS], axis=0)


def landmarks():
    taught = json.loads((SENSORS / "taught.json").read_text())
    obj = taught["objects"]
    right = obj["右侧蓝色周转箱"]
    left = obj["左侧蓝色箱子"]
    return {
        "右蓝箱前面": [right["front_face_x"], np.mean(right["y_range"])],
        "蓝桶前面": obj["蓝色垃圾桶"]["second_view"]["front_face_xy"],
        "货架前沿": [
            taught["marks"]["快递柜前"][0],
            obj["快递柜（灰色货架）"]["front_edge_y"],
        ],
        "左蓝箱近角": [left["x_range"][0], left["y_range"][0]],
        "立牌底座": obj["黑色支架底座"]["centre_xy"],
    }


def validate_alignment(grid, pose):
    refs = landmarks()
    xy = transform(grid.xy[(grid.count > 2) & (grid.height > 0.21)], pose)
    distances = cKDTree(xy).query(list(refs.values()))[0]
    return {k: round(float(d), 4) for k, d in zip(refs, distances)}


def reference_support(grid):
    if not REFERENCE.is_file():
        return None
    im = cv2.imread(str(REFERENCE))
    if im is None or im.shape[:2] != (1554, 1062):
        return None
    ink = (
        (im[:, :, 0] < 200)
        & (im[:, :, 0] == im[:, :, 1])
        & (im[:, :, 1] == im[:, :, 2])
    )
    dist = cv2.distanceTransform((~ink).astype(np.uint8), cv2.DIST_L2, 5)
    # HOME circle and one-metre scale bar in the original reference raster.
    u, v = np.rint([480, 1075] - 80 * grid.xy[:, ::-1]).astype(int).T
    valid = (u >= 0) & (v >= 0) & (u < im.shape[1]) & (v < im.shape[0])
    return dict(
        name=REFERENCE.name,
        inFrame=int(valid.sum()),
        within10cm=round(float((dist[v[valid], u[valid]] <= 8).mean()), 4),
    )


def render(xy, height, deg=0):
    bgra = np.zeros((HEIGHT, WIDTH, 4), np.uint8)
    # Back-project pixel centers into each original 5 cm square. Polygon fills
    # include both endpoints, which would expand the outline by one pixel.
    center = pixels(xy)
    offsets = np.indices((9, 9)).reshape(2, -1).T - 4
    uv = np.floor(center[:, None, :]).astype(int) + offsets
    back = (uv + 0.5 - center[:, None, :])[:, :, ::-1] @ rotation(deg)
    half = STEP * 50
    inside = ((back >= -half) & (back < half) & (uv >= 0) & (uv < [WIDTH, HEIGHT])).all(
        axis=2
    )
    cells, idx = np.nonzero(inside)
    u, v = uv[cells, idx].T
    palette = np.array(COLORS, dtype=np.uint8)[:, [2, 1, 0, 3]]
    bgra[v, u] = palette[np.searchsorted(BREAKS, height[cells])]
    return bgra


def main():
    grid = load_cells(SENSORS / "grid.npz")
    fits = {k: fit_scan(grid, k).tolist() for k in SCANS}
    pose = np.mean(list(fits.values()), axis=0)
    xy = transform(grid.xy, pose)
    uv = pixels(xy)
    shown = ((uv >= 0) & (uv < [WIDTH, HEIGHT])).all(axis=1)
    image = render(xy[shown], grid.height[shown], pose[2])
    if not cv2.imwrite(str(OUT / "grid.png"), image):
        raise OSError("Cannot save overlay")
    meta = dict(
        utc=grid.utc,
        source="grid_last.npz",
        grid_m=STEP,
        total=len(xy),
        visible=int(shown.sum()),
        width=WIDTH,
        height=HEIGHT,
        x=[-3.85, 6.35],
        z=[-1.05, 5.7],
        imageAxes=["+Y left", "+X forward"],
        transform="taughtXY = R(yawDeg) @ gridXY + [dx,dy]",
        dx=pose[0],
        dy=pose[1],
        yawDeg=pose[2],
        fits=fits,
        scanPriors_X_Y_yawDeg_height=body_poses(),
        originalMap=reference_support(grid),
        heightBreaks_m=BREAKS,
        rgba=COLORS,
        nearestCell_m=validate_alignment(grid, pose),
        note="12月15日障碍记忆栅格。与17日两次独立雷达近似配准。空白含未观测区。最近格距离不等于定位精度，部分箱体和墙面未吻合。",
    )
    (OUT / "grid.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n"
    )
    print(meta)


if __name__ == "__main__":
    main()
