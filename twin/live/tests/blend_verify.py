"""Blender readback contract. Run with --background --factory-startup --disable-autoexec."""

import json
import math
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HOME = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((HOME / path).read_text(encoding="utf-8"))


def world_vertices(obj):
    verts = np.empty(3 * len(obj.data.vertices), "f")
    obj.data.vertices.foreach_get("co", verts)
    matrix = np.array(obj.matrix_world)
    return verts.reshape((-1, 3)) @ matrix[:3, :3].T + matrix[:3, 3]


def check_robot(root, expected, xyz, yaw, detail):
    pos = root.matrix_world.translation
    assert (pos - Vector(xyz)).length < 1e-4, (root.name, pos, xyz)
    linear = root.matrix_world.to_3x3()
    forward = linear @ Vector([0, -1, 0])
    assert (forward - Vector((math.sin(yaw), -math.cos(yaw), 0))).length < 1e-4
    assert (linear @ Vector([0, 0, 1])).z > 0.9999
    meshes = [o for o in root.children_recursive if o.type == "MESH"]
    assert len(meshes) == expected
    pose = {obj.name: world_vertices(obj) for obj in meshes}
    all_verts = np.concatenate(list(pose.values()))
    low = all_verts.min(axis=0)
    high = all_verts.max(axis=0)
    assert abs(low[2]) < 0.002, (root.name, low)
    if root.name in ("LowDog", "LiveDog"):
        assert 0.17 < high[2] < 0.3
    else:
        assert 0.49 < high[2] < 0.51
    wheels = {k: float(pts[:, 2].min()) for k, pts in pose.items() if "FOOT_LINK" in k}
    assert len(wheels) == 4 and min(wheels.values()) >= -0.001
    if root.name == "DogRoot":
        assert np.allclose(high - low, [0.5733, 0.78345, 0.5036], atol=0.001)
        assert len([o for o in root.children_recursive if "JOINT" in o.name]) == 16
    detail[root.name] = dict(
        origin=list(pos),
        forward=list(forward),
        mesh_count=len(meshes),
        low=low.tolist(),
        high=high.tolist(),
        wheels_min_z=wheels,
        triangles=sum(len(o.data.polygons) for o in meshes),
    )


def check_low_dog(site, detail):
    root = bpy.data.objects["LowDog"]
    second = site["scans"][1]
    check_robot(root, 17, (second["x"], -second["z"], 0), second["yaw"], detail)
    local = load("dist/low.json")
    linked = {obj.data for obj in bpy.data.objects["ScanDog"].children_recursive if obj.type == "MESH"}
    low_meshes = {obj.data for obj in root.children_recursive if obj.type == "MESH"}
    assert linked == low_meshes and len(linked) == 17
    nodes = [root, *root.children_recursive]
    assert len(nodes) == len(local) == 35
    max_angle = 0.0
    for obj in nodes:
        key = obj.name.removeprefix("S2.")
        x, y, z, qx, qy, qz, qw = local[key]
        assert (obj.matrix_local.translation - Vector((x, -z, y))).length < 1e-5
        q = np.array(obj.matrix_local.to_quaternion())
        target = np.array([qw, qx, -qz, qy])
        error = min(np.linalg.norm(q - target), np.linalg.norm(q + target))
        max_angle = max(error, max_angle)
        assert error < 1e-5
    detail[root.name]["max_quaternion_norm_error"] = float(max_angle)
    detail[root.name]["verified_local_transforms"] = len(nodes)
    detail[root.name]["shared_meshes"] = len(linked)


def check_snapshot(detail):
    pose = load("dist/pose.json")
    root = bpy.data.objects["LiveDog"]
    assert root["snapshot_unix"] == pose["at"]
    assert root.users_collection[0].name.startswith("13 ")
    angle = math.radians(pose["yaw"])
    check_robot(root, 17, (pose["y"], -pose["x"], 0), angle, detail)
    cad = bpy.data.objects["LowDog"]
    expected = {o.name.removeprefix("S2."): o for o in cad.children_recursive}
    actual = {o.name.removeprefix("Snapshot."): o for o in root.children_recursive}
    assert set(actual) == set(expected)
    for key, node in actual.items():
        assert node.data == expected[key].data
        assert np.allclose(node.matrix_local, expected[key].matrix_local, atol=1e-6), (
            key,
            node.matrix_local,
            expected[key].matrix_local,
        )
    arrow = bpy.data.objects["Snapshot heading"]
    assert np.allclose(arrow.matrix_world, root.matrix_world)
    detail["LiveDog"].update(
        yaw_deg=pose["yaw"], snapshot_utc=root["snapshot_utc"], posture_reference="LowDog"
    )


def check_video_cloud(detail):
    obj = bpy.data.objects["SfM.Video"]
    with (HOME / "dist/video-points.ply").open("rb") as stream:
        header = iter(lambda: stream.readline() or b"end_header\n", b"end_header\n")
        (n,) = [int(row.split()[2]) for row in header if row.startswith(b"element vertex ")]
        pts = np.loadtxt(stream, dtype="f")
    assert len(pts) == n
    assert np.allclose(world_vertices(obj), pts[:, [0, 2, 1]] * [1.0, -1.0, 1.0], atol=1e-5)
    detail["video_points_verified"] = len(pts)


def check_move(dog, detail):
    watch = tuple(
        bpy.data.objects[k]
        for k in ("Environment", "ScanDog", "LowDog", "LiveDog", "DogRoot")
        if k != dog.name
    )
    fixed = [o.matrix_world.copy() for o in watch]
    before = [(o, o.matrix_world.translation.copy()) for o in dog.children_recursive]
    offset = Vector((0.22, -0.32, 0))
    dog.location += offset
    bpy.context.view_layer.update()
    assert all((o.matrix_world.translation - pos - offset).length < 0.0001 for o, pos in before)
    assert all(o.matrix_world == pose for o, pose in zip(watch, fixed))
    if dog.name == "LiveDog":
        assert np.allclose(bpy.data.objects["Snapshot heading"].matrix_world, dog.matrix_world)
    dog.location -= offset
    bpy.context.view_layer.update()
    assert all((o.matrix_world.translation - pos).length < 0.0001 for o, pos in before)
    detail["move_and_restore_" + dog.name] = dict(
        offset_m=list(offset), moved_nodes=len(before), static=[o.name for o in watch]
    )


def check_composition(scene, camera, detail):
    """Project actual meshes, not the object's unrotated local bounding box."""
    graph = bpy.context.evaluated_depsgraph_get()
    projection = camera.calc_matrix_camera(graph, x=1920, y=1080)
    matrix = np.asarray(projection @ camera.matrix_world.inverted())
    objects = bpy.data.collections["01  场地与设备"].all_objects
    xyz = np.concatenate([world_vertices(o) for o in objects if o.type == "MESH"])
    clip = xyz @ matrix[:, :3].T + matrix[:, 3]
    assert np.all(clip[:, 3] > 0)
    uv = (clip[:, :2] / clip[:, 3, None] + 1.0) * 0.5
    lo, hi = uv.min(axis=0), uv.max(axis=0)
    center = (lo + hi) * 0.5
    assert np.allclose(center, [0.5, 0.5], atol=0.002), (camera.name, center)
    assert np.min(lo) > 0.02 and np.max(hi) < 0.98
    assert np.max(hi - lo) > 0.89
    detail[camera.name].update(min_uv=lo.tolist(), max_uv=hi.tolist(), center_uv=center.tolist())


def check_crop(detail):
    valid = []
    windows = set(bpy.data.objects["WindowBank"].children_recursive)
    payload = set(bpy.data.objects["VideoPayload"].children_recursive)
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        if obj not in payload:
            assert not obj.name.startswith(
                ("Stack_", "Grass", "TurfFloor", "Umbrella", "Garden", "Carton_")
            ), obj.name
        coords = world_vertices(obj)
        if not len(coords):
            continue
        window = obj in windows
        limit = 0.045 if window else 1e-5
        assert coords[:, 0].min() >= -2.56 - limit and coords[:, 0].max() <= 2.76 + limit, (
            obj.name,
            coords[:, 0].min(),
            coords[:, 0].max(),
        )
        assert coords[:, 1].min() >= -5.50001, (obj.name, coords[:, 1].min())
        valid.append(obj.name)
    slab = world_vertices(bpy.data.objects["EpoxyFloor"])
    assert np.allclose(
        [slab[:, 0].min(), slab[:, 0].max(), slab[:, 1].min()], [-2.56, 2.76, -5.50], atol=1e-4
    )
    detail["cropped_scene"] = dict(verified_meshes=len(valid), x=[-2.56, 2.76], z_max=5.5)


def check_cameras(scene, detail):
    cameras = [o for o in scene.objects if o.type == "CAMERA"]
    assert len(cameras) == 4
    assert len(scene.timeline_markers) == 4
    views = {}
    for frame in (1, 31, 61, 91):
        scene.frame_set(frame)
        camera = scene.camera
        views[camera.name] = dict(frame=frame, position=list(camera.location))
        if frame in (1, 31):
            check_composition(scene, camera, views)
        uv = world_to_camera_view(scene, camera, Vector([0, 0, 0.23]))
        assert 0 < uv.x < 1 and 0 < uv.y < 1 and uv.z > 0, uv
    assert len(views) == 4
    ref = load("qa/vision/cameras.json")["29"]
    w, h = ref["image_wh"]
    deltas = []
    obs_errors = []
    for point in ref["points"]:
        x, y, z = point["xyz"]
        p = world_to_camera_view(scene, scene.camera, Vector([x, -z, y]))
        pixel = np.array([p.x * w, (1 - p.y) * h])
        cvp = np.array(ref["K"]) @ (np.array(ref["R"]) @ point["xyz"] + ref["t"])
        deltas.append(float(np.linalg.norm(pixel - cvp[:2] / cvp[2])))
        obs_errors.append(float(np.linalg.norm(pixel - point["uv"])))
    assert deltas and max(deltas) < 0.01, deltas
    detail["camera_switch"] = views
    detail["frame_29"] = dict(
        blender_to_cv_max_px=max(deltas),
        observed_median_px=float(np.median(obs_errors)),
        observed_max_px=max(obs_errors),
        n=len(deltas),
        size=[w, h],
    )
    scene.frame_set(1)


def check_built_landmarks(scene, detail):
    # Compare actual scene locations (not fitted video point positions) to the hand annotations.
    ref = load("qa/vision/cameras.json")["29"]
    w, h = ref["image_wh"]
    scene.frame_set(91)
    observed = {p["id"]: np.array(p["uv"]) for p in ref["points"]}
    landmarks = {}
    for segment, a, b in [("DockL", "Lout", "Lin"), ("DockR", "Rin", None), ("Return", None, "Rend")]:
        parts = bpy.data.objects["Fence_" + segment].children_recursive
        pts = np.concatenate(
            [world_vertices(o) for o in parts if o.type == "MESH" and "_Stud_" not in o.name]
        )
        x0, y, z0 = pts.min(axis=0)
        x1, back, z1 = pts.max(axis=0)
        for name, x in ((a, x0), (b, x1)):
            if name:
                landmarks[name] = (x, y, z1)
                landmarks[name + "0"] = (x, y, z0)
        if segment == "DockL":
            landmarks["Lback"] = (x1, back, z1)
        if segment == "DockR":
            landmarks["Rback"] = (x0, back, z1)
    for label, name in [
        ("sensor", "Payload_Cylinder"),
        ("portL", "PowerOutlet1"),
        ("portR", "PowerOutlet2"),
    ]:
        landmarks[label] = bpy.data.objects[name].matrix_world.translation
    errors = {}
    for name, xyz in landmarks.items():
        p = world_to_camera_view(scene, scene.camera, Vector(xyz))
        pixel = np.array([p.x * w, (1.0 - p.y) * h])
        errors[name] = round(float(np.linalg.norm(pixel - observed[name])), 3)
    detail["built_frame_29"] = dict(
        points="Barrier envelope corners without studs, cylindrical accessory and wall socket centers",
        errors_px=errors,
        n=len(errors),
        median_px=float(np.median(list(errors.values()))),
        max_px=max(errors.values()),
    )
    scene.frame_set(1)


def check_wall(site, detail):
    xyz = world_vertices(bpy.data.objects["WindowWall"])
    # Derive the exact slope by following the oriented wall's long edge.
    mat = bpy.data.objects["WindowWall"].matrix_world.to_3x3()
    x_axis = mat @ Vector((1, 0, 0))
    slope = -x_axis.y / x_axis.x
    intercept = float(np.max(-xyz[:, 1] - xyz[:, 0] * slope))
    outputs = {}
    for scan in site["scans"]:
        residual = (slope - scan["slope"]) * np.array([-2, 2]) + (intercept - scan["wall"])
        outputs[scan["id"]] = float(np.abs(residual).max())
    detail["wall_vs_scan_fits"] = dict(
        slope=slope, intercept=intercept, range_left_m=[-2, 2], max_abs_m=outputs
    )
    assert max(outputs.values()) < 0.02, outputs


def check_annotations(site, detail):
    counts = {}
    for category in ("marks", "objects", "scans"):
        for pt in site[category]:
            anchor = bpy.data.objects[category + "." + pt["id"]]
            up = pt["y"] if category == "objects" else 0.0
            expected = Vector([pt["x"], -pt["z"], up])
            assert (anchor.matrix_world.translation - expected).length < 1e-4
            if category != "objects":
                assert abs(anchor.rotation_euler.z - pt["yaw"]) < 1e-4
            assert len(anchor.children_recursive) >= 2
        counts[category] = len(site[category])
    assert counts["marks"] == 5 and counts["scans"] == 2 and counts["objects"] > 0
    detail["coordinate_anchors_verified"] = counts


def check_empty_equipment(site, detail):
    forbidden = (
        "Adapter",
        "PowerStrip",
        "Charger",
        "PowerFlex",
        "SignalLead",
        "WhiteCap",
        "ShelfDrink",
        "DrinkingWater",
        "BottleBody",
        "NeckSeal",
        "LabelBand",
        "PaperFile",
        "PinkLabel",
        "A05",
        "GreenBag",
        "TopFold",
        "Receipt",
        "objects.A05",
        "ID A05",
    )
    remnants = [obj.name for obj in bpy.data.objects if obj.name.startswith(forbidden)]
    assert not remnants, remnants
    assert not any("A05" in text.as_string() for text in bpy.data.texts)
    assert not any("A05" in curve.body for curve in bpy.data.curves if hasattr(curve, "body"))
    ids = {entry["id"] for entry in site["objects"]}
    assert ids == {"A01", "A02", "A03", "A04", "A06"}
    for i in (1, 2):
        assert bpy.data.objects[f"PowerOutlet{i}"].type == "MESH"
        for j in (0, 1):
            assert bpy.data.objects[f"Contact_{i}_{j}"].type == "MESH"
    for rack in ("A03", "ShortRack"):
        shelves = [
            obj for obj in bpy.data.objects[rack].children_recursive if obj.name.startswith("Shelf_")
        ]
        assert len(shelves) == 4
    for key in ("A01", "A04"):
        crates = bpy.data.objects[key].children
        assert len(crates) == 2 and all(c.name.startswith("Crate_") for c in crates)
    # Verify the actual clear volume, including renamed props and occluded geometry.
    clear_boxes = [
        ((1.84, -5.03, 0.7801), (2.21, -3.21, 1.36)),
        ((0.87, -3.01, 0.7801), (1.75, -2.70, 1.36)),
        ((-0.99, -2.56, 0.24), (-0.75, -2.33, 0.54)),
        ((2.04, -2.40, 0.24), (2.33, -2.16, 0.54)),
        ((-0.76, 0.25, 0.001), (-0.13, 0.99, 0.42)),
    ]
    for obj in bpy.data.objects["Environment"].children_recursive:
        if obj.type != "MESH":
            continue
        xyz = world_vertices(obj)
        for lo, hi in clear_boxes:
            assert not ((xyz > lo) & (xyz < hi)).all(axis=1).any(), (obj.name, lo, hi)
    detail["equipment_verified"] = dict(
        clear_volumes=len(clear_boxes),
        item_ids=sorted(ids),
        outlets=2,
        racks=2,
        shelves_per_rack=4,
        stored_crates=4,
        removed_items_found=remnants,
    )


def check_sign(detail):
    sign = bpy.data.objects["A06"]
    aim = math.pi / 2 - 1.37
    matrix = sign.matrix_world
    center = matrix.translation
    assert (center - Vector((0.8, -5.0, 0.0))).length < 1.0e-5
    normal = matrix.to_3x3() @ Vector((0, -1, 0))
    target = Vector((math.sin(aim), -math.cos(aim), 0))
    assert (normal - target).length < 1.0e-5
    panels = [o for o in sign.children_recursive if o.name.startswith("Panel")]
    assert len(panels) == 2
    positions = [o.matrix_world.translation for o in panels]
    measured = (positions[0] - positions[1]).normalized()
    assert abs(abs(measured.dot(target)) - 1) < 1.0e-5
    detail["placard_verified"] = dict(
        center_blender_m=list(center),
        measured_yaw_rad=math.atan2(normal.x, -normal.y),
        turn_from_previous_deg=90,
        normal_blender=list(normal),
    )


def check_lidar(detail):
    with (HOME / "dist/laser.ply").open("rb") as f:
        header = iter(lambda: f.readline() or b"end_header\n", b"end_header\n")
        sizes = [int(line.split()[2]) for line in header if line.startswith(b"element vertex")]
        pts = np.fromfile(
            f, dtype=[("xyz", "<f4", 3), ("rgb", "u1", 3), ("scan", "u1"), ("sensor", "u1")]
        )
    assert sizes == [len(pts)]
    counts = {}
    for scan in (1, 2):
        obj = bpy.data.objects[f"AIRY.{scan}"]
        subset = pts[pts["scan"] == scan]
        coords = subset["xyz"][:, [0, 2, 1]].copy()
        coords[:, 1] *= -1.0
        assert len(coords) > 1000 and np.allclose(world_vertices(obj), coords, atol=1e-5)
        sensors = np.empty(len(coords), dtype="i")
        obj.data.attributes["sensor"].data.foreach_get("value", sensors)
        assert np.array_equal(sensors, subset["sensor"]) and set(sensors) == {1, 2}
        assert obj.data.color_attributes.active_color is not None
        assert obj.modifiers and obj.modifiers[0].type == "NODES"
        counts[obj.name] = dict(
            points=len(coords), front=int(np.sum(sensors == 1)), rear=int(np.sum(sensors == 2))
        )
    assert sum(v["points"] for v in counts.values()) == len(pts)
    detail["lidar_data_matches"] = counts


def check_grid(detail):
    spec = load("dist/grid.json")
    with np.load(HOME / "inputs/sensors/grid.npz", allow_pickle=False) as grid:
        p = (grid["i"] + 0.5) * spec["grid_m"] + grid["ox"]
        q = (grid["j"] + 0.5) * spec["grid_m"] + grid["oy"]
        angle = np.radians(spec["yawDeg"])
        x = spec["dx"] + np.cos(angle) * p - np.sin(angle) * q
        y = spec["dy"] + np.sin(angle) * p + np.cos(angle) * q
        expected = np.column_stack([y, -x, grid["h"]])
    within = (y >= spec["x"][0]) & (y < spec["x"][1]) & (x >= spec["z"][0]) & (x < spec["z"][1])
    assert np.allclose(spec["x"], [-2.56, 2.76]) and np.allclose(spec["z"], [-1.05, 5.5])
    assert within.sum() == spec["visible"]
    seen = {}
    for obj in bpy.data.collections["11  机载地图 · 高度栅格"].objects:
        idx = np.empty(len(obj.data.polygons), dtype="i")
        obj.data.attributes["source_index"].data.foreach_get("value", idx)
        points = world_vertices(obj)
        for face, index in zip(obj.data.polygons, idx):
            vertices = points[np.array(face.vertices)]
            center = expected[index]
            delta = (vertices[:, :2] - center[:2]) @ np.array(
                [[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]]
            )
            assert np.abs(delta).max() <= spec["grid_m"] * 0.5 + 1e-5
            assert np.allclose(vertices[:, 2], center[2])
            assert np.all(vertices.min(axis=0) <= center + 1e-5) and np.all(
                vertices.max(axis=0) >= center - 1e-5
            )
            if len(vertices) == 4 and np.allclose(
                np.linalg.norm(delta, axis=1), np.sqrt(0.5) * spec["grid_m"]
            ):
                assert np.allclose(vertices.mean(axis=0), center, atol=1e-5)
        seen.update({int(i): obj.name for i in idx})
    assert set(seen) == set(np.flatnonzero(within))
    detail["grid_verified"] = dict(
        visible=len(seen), grid_m=spec["grid_m"], source=spec["source"], utc=spec["utc"]
    )


def main():
    path = HOME / "dist/Twin.blend"
    assert path.is_file(), "Missing Blender engineering scene"
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
    site = load("dist/site.json")
    sc = bpy.context.scene
    assert sc.unit_settings.system == "METRIC" and sc.unit_settings.scale_length == 1
    assert bpy.context.view_layer.objects.active.name == "LiveDog"
    assert bpy.data.objects["LiveDog"].visible_get() and not bpy.data.objects["DogRoot"].visible_get()
    detail = dict(
        blender=bpy.app.version_string,
        objects=len(sc.objects),
        materials=len(bpy.data.materials),
        units_m=1,
        frame=1,
        frame_axes="map(X,Y,Z) => Blender(Y,-X,Z)",
    )
    check_cameras(sc, detail)
    layers = list(bpy.context.view_layer.layer_collection.children)
    assert len([l for l in layers if l.hide_viewport]) >= 4
    for layer in layers:
        layer.hide_viewport = False
    bpy.context.view_layer.update()
    dog = bpy.data.objects["DogRoot"]
    check_robot(dog, 51, (0, 0, 0), 0, detail)
    scan = site["scans"][0]
    check_robot(bpy.data.objects["ScanDog"], 17, (scan["x"], -scan["z"], 0), scan["yaw"], detail)
    check_low_dog(site, detail)
    check_snapshot(detail)
    check_video_cloud(detail)
    check_move(dog, detail)
    check_move(bpy.data.objects["LiveDog"], detail)
    check_annotations(site, detail)
    check_empty_equipment(site, detail)
    check_sign(detail)
    check_built_landmarks(sc, detail)
    check_wall(site, detail)
    check_lidar(detail)
    check_grid(detail)
    check_crop(detail)
    detail["status"] = "PASS"
    (HOME / "qa/blend.json").write_text(
        json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("PASS Blender reopen and numerical validation")


if __name__ == "__main__":
    main()
