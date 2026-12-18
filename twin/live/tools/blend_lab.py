"""Assemble the editable L2U site w/ Blender 4.5 LTS, using only local files."""

from datetime import datetime, timezone
from pathlib import Path
import json
import math
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME / "tools"))
from blend_cloud import add_clouds, add_grid

DEST = HOME / "dist"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collection(name, color, hidden=False):
    layer = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(layer)
    layer.color_tag = "COLOR_" + str(color).zfill(2)
    layer.hide_render = hidden
    return layer


def assign_tree(name, target):
    root = bpy.data.objects[name]
    for obj in [root, *root.children_recursive]:
        for parent in obj.users_collection:
            parent.objects.unlink(obj)
        target.objects.link(obj)
        if obj.type == "EMPTY":
            obj.empty_display_size = 0.025
        elif obj.type == "MESH":
            mat = obj.active_material
            if mat:
                obj.color = mat.diffuse_color
            if "FOOT_LINK" in obj.name:
                obj.color = (0.017, 0.021, 0.028, 1)
            elif "BASE_LINK" in obj.name:
                obj.color = (0.49, 0.30, 0.18, 1)
    root.empty_display_size = 0.55
    root.empty_display_type = "CIRCLE"
    return root


def add_low_pose(scan_dog, stamp):
    """Reuse S1 mesh datablocks, only the S2 local transforms and metadata differ."""
    layer = collection("12  S2 低姿 · 实测关节", 6, True)
    poses = load(DEST / "low.json")
    base = [scan_dog, *scan_dog.children_recursive]
    keys = {o: ("LowDog" if o == scan_dog else o.name.split(".")[0]) for o in base}
    if set(keys.values()) != set(poses) or len(poses) != 35:
        raise ValueError("Incomplete S2 joint hierarchy")
    clones = {}
    for source, name in keys.items():
        title = name if source == scan_dog else "S2." + name
        obj = bpy.data.objects.new(title, source.data)
        layer.objects.link(obj)
        obj.color = source.color
        if source.type == "EMPTY":
            obj.empty_display_type = source.empty_display_type
            obj.empty_display_size = source.empty_display_size
        clones[source] = obj
    for source, obj in clones.items():
        if source != scan_dog:
            obj.parent = clones[source.parent]
        transform = poses[keys[source]]
        if len(transform) != 7 or not all(math.isfinite(x) for x in transform):
            raise ValueError("Invalid S2 local transform")
        x, y, z, i, j, k, w = transform
        if abs(i * i + j * j + k * k + w * w - 1.0) > 1.0e-6:
            raise ValueError("Invalid S2 local rotation")
        obj.location = (x, -z, y)
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = (w, i, -k, j)
    root = clones[scan_dog]
    root["source"] = "S2 · IMU and joint states"
    root["laser_utc"] = stamp
    sample = load(HOME / "inputs/dog/low.json")
    root["joint_stamp_utc"] = sample["joint_stamp_utc"]
    root["imu"] = sample["imu"]
    for src, clone in clones.items():
        if keys[src].endswith("_JOINT"):
            clone["angle_rad"] = sample["angles"][keys[src]]


def add_snapshot():
    """The saved snapshot uses its recorded planar transform and the separate S2 joint pose."""
    p = load(DEST / "pose.json")
    if p["posture"] != "lie_down" or not all(math.isfinite(p[key]) for key in ("x", "y", "yaw", "at")):
        raise ValueError("Expected a finite pose in degrees and a low posture")
    if not -2.56 <= p["y"] <= 2.76 or not -1.05 <= p["x"] <= 5.5:
        raise ValueError("Snapshot outside the cropped site")
    at = datetime.fromtimestamp(p["at"], tz=timezone.utc)
    layer = collection("13  快照 · " + at.strftime("%Y-%m-%d %H.%M UTC"), 6)
    source = bpy.data.objects["LowDog"]
    nodes = {obj: obj.copy() for obj in [source, *source.children_recursive]}
    for old, new in nodes.items():
        layer.objects.link(new)
        new.name = "LiveDog" if old == source else "Snapshot." + old.name.removeprefix("S2.")
        new.parent = None if old == source else nodes[old.parent]
    live = nodes[source]
    live.id_properties_clear()
    live.location = (p["y"], -p["x"], 0)
    live.rotation_mode = "XYZ"
    live.rotation_euler = (0, 0, math.radians(p["yaw"]))
    live["snapshot_unix"] = float(p["at"])
    live["snapshot_utc"] = at.isoformat()
    live["yaw_deg"] = float(p["yaw"])
    live["map_X"] = float(p["x"])
    live["map_Y"] = float(p["y"])
    live["source"] = "Recorded local planar pose. Reference joints and body pitch from S2."
    marker = obj_in(layer, "Snapshot heading", None, (0, 0, 0))
    marker.empty_display_size = 0.04
    marker.constraints.new("COPY_TRANSFORMS").target = live
    color = ink("Snapshot · Heading", (0.002, 0.34, 0.216))
    arc(marker, 0.427, 0.447, 0.019, color, "Position")
    flat(
        marker,
        "Nose",
        [(-0.088, -0.46, 0.026), (0, -0.595, 0.026), (0.088, -0.46, 0.026), (0, -0.494, 0.026)],
        color,
    )
    return live


def import_assets(site):
    stage = collection("01  场地与设备", 4)
    robot = collection("02  视频卧姿 · 示意", 3, True)
    scan = collection("03  S1 站姿 · 实测关节", 5, True)
    for filename in ["lab.glb", "scan.glb"]:
        bpy.ops.import_scene.gltf(filepath=str(DEST / filename), import_pack_images=True)
    assign_tree("Environment", stage)
    assign_tree("DogRoot", robot)
    scan_dog = assign_tree("ScanDog", scan)
    add_low_pose(scan_dog, site["scans"][1]["stamp"])
    for layer in list(bpy.data.collections):
        if not layer.objects and not layer.children:
            bpy.data.collections.remove(layer)
    return add_snapshot()


def ink(name, rgb):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*rgb, 1.0)
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Emission Color"].default_value = mat.diffuse_color
    shader.inputs["Emission Strength"].default_value = 0.24
    return mat


def obj_in(col, name, data, pos, parent=None, mat=None):
    obj = bpy.data.objects.new(name, data)
    col.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    if mat:
        obj.data.materials.append(mat)
        obj.color = mat.diffuse_color
        obj.visible_shadow = False
    return obj


def flat(parent, name, points, mat, faces=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], faces or [tuple(range(len(points)))])
    data.update()
    return obj_in(parent.users_collection[0], name, data, (0, 0, 0), parent, mat)


def arc(parent, inner, outer, h, mat, name):
    n = 80
    points = [
        (r * math.cos(a * math.tau / n), r * math.sin(a * math.tau / n), h)
        for r in (inner, outer)
        for a in range(n)
    ]
    faces = [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    flat(parent, name, points, mat, faces)


def label(parent, mat, pos, size, tilt=0):
    prefix, text = parent.name.split(".", 1)
    curve = bpy.data.curves.new(prefix + " · " + text, "FONT")
    curve.body = text
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.size = size
    curve.extrude = 0.001
    curve.offset = 0.001
    obj = obj_in(parent.users_collection[0], "ID " + text, curve, pos, parent, mat)
    obj.rotation_euler = (tilt, 0, -parent.rotation_euler.z)


def station(anchor, color, white):
    origin = anchor.name == "marks.O"
    # Keep the origin visible under the robot without doubling the snapshot heading.
    if origin:
        arc(anchor, 0.036, 0.051, 0.006, color, "Origin")
        flat(
            anchor,
            "Origin tick",
            [(-0.018, -0.056, 0.006), (0, -0.09, 0.006), (0.018, -0.056, 0.006)],
            color,
        )
        label(anchor, color, (0.48, -0.24, 0.014), 0.125)
        return
    r = 0.265 if anchor.name.startswith("scans.") else 0.19
    arc(anchor, r - 0.018, r, 0.010, color, "Direction ring")
    flat(
        anchor,
        "Heading",
        [
            (-0.074, -r - 0.009, 0.016),
            (0, -r - 0.11, 0.016),
            (0.074, -r - 0.009, 0.016),
            (0, -r - 0.037, 0.016),
        ],
        color,
    )
    if anchor.name.startswith("scans."):
        return
    arc(anchor, 0.00001, 0.146, 0.009, color, "Marker plate")
    label(anchor, white, (0, 0, 0.014), 0.158)


def leader(anchor, delta, color, white):
    tip = Vector(delta)
    curve = bpy.data.curves.new("Location", "CURVE")
    curve.dimensions = "3D"
    spline = curve.splines.new("POLY")
    spline.points.add(1)
    spline.points[0].co = (0, 0, 0, 1)
    spline.points[1].co = (*tip, 1)
    curve.bevel_depth = 0.005
    curve.bevel_resolution = 2
    obj_in(anchor.users_collection[0], "Pointer", curve, (0, 0, 0), anchor, color)
    tilt = math.radians(54)
    basis = Matrix.Rotation(-anchor.rotation_euler.z, 3, "Z") @ Matrix.Rotation(tilt, 3, "X")
    corners = [(-0.164, -0.09, 0), (0.164, -0.09, 0), (0.164, 0.09, 0), (-0.164, 0.09, 0)]
    flat(anchor, "Plate", [tip + basis @ Vector(pt) for pt in corners], color)
    label(anchor, white, tip + basis @ Vector((0, 0, 0.002)), 0.126, tilt)


def annotations(site):
    white = ink("Type · White", (0.99, 0.99, 0.99))
    styles = {
        "marks": ("04  示教工位 · 机身朝向", 5, (0.025, 0.14, 0.37)),
        "objects": ("05  物品 · 测量位置", 2, (0.83, 0.135, 0.024)),
        "scans": ("06  S1 / S2 · 采样位置", 6, (0.4, 0.065, 0.64)),
    }
    for key, (title, tag, rgb) in styles.items():
        layer = collection(title, tag, key != "marks")
        color = ink("Type · " + key, rgb)
        for entry in site[key]:
            name = key + "." + entry["id"]
            pos = (entry["x"], -entry["z"], entry["y"] if key == "objects" else 0.0)
            anchor = obj_in(layer, name, None, pos)
            anchor.empty_display_size = 0.05
            anchor.rotation_euler.z = entry.get("yaw", 0)
            for k, v in entry.items():
                if type(v) in (str, int, float):
                    anchor[k] = v
            if key == "marks":
                station(anchor, color, white)
            elif key == "scans":
                leader(anchor, (-0.47, 0, 0.71), color, white)
                station(anchor, color, white)
            else:
                shifts = {
                    "A03": (-0.38, 0.39, 0.35),
                    "A06": (-0.45, -0.17, 0.28),
                }
                leader(anchor, shifts.get(entry["id"], (-0.12, 0.025, 0.32)), color, white)


def pointclouds():
    clouds = [
        collection("07  双雷达 · S1", 5, True),
        collection("08  双雷达 · S2", 5, True),
        collection("09  视频 · 稀疏点云", 7, True),
    ]
    add_clouds(DEST, clouds)
    add_grid(
        HOME / "inputs/sensors/grid.npz",
        load(DEST / "grid.json"),
        collection("11  机载地图 · 高度栅格", 4, True),
    )


def look(obj, pos, at):
    obj.location = pos
    obj.rotation_euler = (Vector(at) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()


def match(camera, info):
    """OpenCV camera +Y down +Z into scene, world coordinates in Three.js."""
    world_to_cv = Matrix(info["R"]).to_4x4()
    world_to_cv.translation = Vector(info["t"])
    camera.matrix_world = (
        Matrix.Rotation(math.pi / 2, 4, "X") @ world_to_cv.inverted() @ Matrix.Diagonal((1, -1, -1, 1))
    )
    width, height = info["image_wh"]
    k = info["K"]
    camera.data.lens = camera.data.sensor_width * k[0][0] / width
    camera.data.shift_x = (width * 0.5 - k[0][2]) / width
    camera.data.shift_y = (k[1][2] - height * 0.5) / width
    camera["sample_index"] = 29


def frame_stage(scene, camera, xyz):
    """Fit all cropped vertices within 92% of the frame, centering on the image plane."""
    graph = bpy.context.evaluated_depsgraph_get()
    bpy.context.view_layer.update()
    projection = camera.calc_matrix_camera(graph, x=1920, y=1080)
    matrix = np.array(projection @ camera.matrix_world.inverted())
    coords = xyz @ matrix[:, :3].T + matrix[:, 3]
    if np.any(coords[:, 3] <= 0):
        raise ValueError("Overview camera behind a static object")
    projected = coords[:, :2] / coords[:, 3, None]
    lower, upper = projected.min(axis=0), projected.max(axis=0)
    scale = 1.84 / np.max(upper - lower)
    if camera.data.type == "ORTHO":
        camera.data.ortho_scale /= scale
    else:
        camera.data.lens *= scale
    center = (lower + upper) * scale / 4
    camera.data.shift_x = center[0]
    camera.data.shift_y = center[1] * 9 / 16


def stage_vertices():
    all_points = []
    for obj in bpy.data.collections["01  场地与设备"].all_objects:
        if obj.type != "MESH":
            continue
        local = np.empty(3 * len(obj.data.vertices), "f")
        obj.data.vertices.foreach_get("co", local)
        matrix = np.asarray(obj.matrix_world)
        all_points.append(local.reshape((-1, 3)) @ matrix[:3, :3].T + matrix[:3, 3])
    return np.concatenate(all_points)


def cameras(scene, col):
    bpy.context.view_layer.update()
    xyz = stage_vertices()
    views = [
        ("01 · 场地总览", (-4.7, -12.5, 9.2), (0.1, -2.15, 0.42), 35.5),
        ("02 · 正交俯视", (0.1, -2.1, 13), (0.1, -2.1, 0), 13.15),
        ("03 · 机器狗", (-0.53, -1.21, 0.61), (0.03, 0.045, 0.105), 35.5),
        ("04 · 视频对位 29", None, None, None),
    ]
    for i, (title, pos, at, mm) in enumerate(views):
        data = bpy.data.cameras.new(title)
        camera = obj_in(col, title, data, (0, 0, 0))
        data.clip_start = 0.02
        data.display_size = 0.18
        data.sensor_fit = "HORIZONTAL"
        data.passepartout_alpha = 1
        if i == 3:
            match(camera, load(HOME / "qa/vision/cameras.json")["29"])
        else:
            look(camera, pos, at)
            if i == 1:
                data.type = "ORTHO"
                data.ortho_scale = mm
            else:
                data.lens = mm
        if i < 2:
            frame_stage(scene, camera, xyz)
        marker = scene.timeline_markers.new(title, frame=1 + i * 30)
        marker.camera = camera
        if i == 0:
            scene.camera = camera
    scene.frame_end = 120
    scene.frame_set(1)


def lighting(scene, col):
    scene.world = bpy.data.worlds.new("Daylight")
    scene.world.use_nodes = True
    sky = scene.world.node_tree.nodes["Background"]
    sky.inputs[0].default_value = (0.84, 0.905, 0.98, 1)
    sky.inputs[1].default_value = 0.37
    # Window-dominated daylight and clear epoxy coat visible at grazing angles.
    floor = bpy.data.objects["EpoxyFloor"].active_material.node_tree.nodes.get("Principled BSDF")
    floor.inputs["Coat Weight"].default_value = 0.64
    floor.inputs["Coat Roughness"].default_value = 0.068
    floor.inputs["Roughness"].default_value = 0.13
    sky_mat = bpy.data.objects["Sky"].active_material.node_tree.nodes.get("Principled BSDF")
    sky_mat.inputs["Emission Strength"].default_value = 1.5
    sky_mat.inputs["Emission Color"].default_value = (0.815, 0.907, 0.96, 1)
    lights = [
        ("Window", (-2.1, 0.25, 5.2), 485, 3.3, (0.96, 0.98, 1)),
        ("Fill", (1, -6, 6.5), 265, 5, (1, 0.94, 0.86)),
        ("Skylight", (2.5, -1, 5.6), 215, 3, (0.81, 0.91, 1)),
    ]
    for name, pos, energy, size, colormap in lights:
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.energy = energy
        lamp.shape = "DISK"
        lamp.size = size
        lamp.color = colormap
        obj = obj_in(col, name, lamp, pos)
        look(obj, pos, (0.1, -2, 0))
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 36
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 5
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"


def instructions(site):
    note = bpy.data.texts.new("使用说明 · L2U.txt")
    note.write("机载位置快照   " + bpy.data.objects["LiveDog"]["snapshot_utc"] + "\n")
    note.write(
        """L2U  |  主场景重建
默认显示集合 13 的位置、朝向快照，采用 S2 的参考关节。实时状态请在配套网页查看。
切换到视频卧姿可先关闭集合 13，再显示集合 02。两版均可分别移动。
1、31、61、91 帧分别切换至全景、正交俯视、机器狗细节与手机样本 29 对位机位。
在相机中查看可按小键盘 0。移动初选的 LiveDog 可联动低姿机体和绿色朝向标记，G 后按 Shift+Z 沿地面移动。
右上角各集合用眼睛图标切换显示，隐藏集合默认关闭渲染。画面标注随集合独立开关。
地图坐标 X 向前、Y 向左、Z 向上。Blender 坐标为 Y、−X、Z，单位米。
视频姿态参考历史关节记录，背载按画面估建。S1 站姿与 S2 低姿来自不同时间。
查看实测低姿时先关闭集合 13，再开启集合 12。站姿和低姿共用机体网格，关节变换独立。
标注存放在相应空物体的自定义属性中，机身工位和物品前沿分开标记。点层 sensor 属性 1 为前雷达，2 为后雷达。
机载档案栅格按历史高度绘格面，未观测处留空。
点云与视频仅近似对齐，未验证测距与导航精度。

"""
    )
    for category in ("marks", "objects", "scans"):
        for pt in site[category]:
            note.write(f'{pt["id"]}    {pt["name"]}    {pt["basis"]}\n')


def interface(dog):
    bpy.ops.object.select_all(action="DESELECT")
    dog.select_set(True)
    layer = bpy.context.view_layer
    layer.objects.active = dog
    for child in layer.layer_collection.children:
        if child.collection.hide_render:
            child.hide_viewport = True
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            view = area.spaces.active
            view.overlay.show_overlays = False
            view.shading.type = "SOLID"
            view.shading.color_type = "OBJECT"
            view.shading.light = "STUDIO"
            view.shading.show_cavity = True
            view.shading.cavity_type = "BOTH"
            view.shading.studio_light = "paint.sl"
            view.region_3d.view_perspective = "CAMERA"
            view.region_3d.view_camera_zoom = 16
            view.region_3d.view_location = (0.1, -2.1, 0.55)
            view.region_3d.view_distance = 10.0
    layer.update()


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "L2U · 现场"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "METERS"
    site = load(DEST / "site.json")
    dog = import_assets(site)
    annotations(site)
    pointclouds()
    optical = collection("10  相机与光照", 3)
    cameras(scene, optical)
    lighting(scene, optical)
    instructions(site)
    interface(dog)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(DEST / "Twin.blend"), compress=True)


if __name__ == "__main__":
    main()
