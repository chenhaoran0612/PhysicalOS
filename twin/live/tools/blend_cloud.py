"""Read the local dual AIRY and image-only layers without external libraries."""

from pathlib import Path

import bpy
import numpy as np

LASER_TYPE = np.dtype([("xyz", "<f4", 3), ("rgb", "u1", 3), ("scan", "u1"), ("sensor", "u1")])


def read_cloud(path: Path, binary: bool):
    with path.open("rb") as stream:
        header = []
        for _ in range(40):
            line = stream.readline(512).decode("ascii").strip()
            if line == "end_header":
                break
            header.append(line)
        else:
            raise ValueError(f"Malformed PLY header in {path.name}")
        fmt = "binary_little_endian" if binary else "ascii"
        if header[:2] != ["ply", f"format {fmt} 1.0"]:
            raise ValueError("Invalid PLY format")
        (n,) = [int(row.split()[2]) for row in header if row.startswith("element vertex ")]
        if not 0 < n <= 1_000_000:
            raise ValueError("Unexpected vertex count")
        if binary:
            data = np.fromfile(stream, dtype=LASER_TYPE, count=n)
            if not np.isin(data["scan"], [1, 2]).all() or not np.isin(data["sensor"], [1, 2]).all():
                raise ValueError("Unknown sensor or scan")
        else:
            rows = np.loadtxt(stream, dtype="f", max_rows=n)
            if rows.shape != (n, 6):
                raise ValueError("Unexpected sparse PLY shape")
            data = np.zeros(n, dtype=LASER_TYPE)
            data["xyz"] = rows[:, :3]
            data["rgb"] = rows[:, 3:]
        if len(data) != n or not np.isfinite(data["xyz"]).all():
            raise ValueError(f"Truncated or corrupt PLY {path.name}")
        return data


def paint():
    material = bpy.data.materials.new("Point cloud · RGB")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    colors = tree.nodes.new("ShaderNodeAttribute")
    colors.attribute_name = "RGB"
    colors.location = (-400, 40)
    glow = tree.nodes.new("ShaderNodeEmission")
    glow.location = (-100, 40)
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    out.location = (100, 40)
    tree.links.new(colors.outputs["Color"], glow.inputs["Color"])
    tree.links.new(glow.outputs[0], out.inputs[0])
    return material


def glyphs(material):
    """Instance a tiny icosahedron at each vertex and preserve sensor attributes."""
    tree = bpy.data.node_groups.new("Point cloud · RGB glyphs", "GeometryNodeTree")
    tree.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    radius = tree.interface.new_socket(name="Radius", in_out="INPUT", socket_type="NodeSocketFloat")
    radius.default_value = 0.008
    radius.min_value = 0.0001
    radius.max_value = 0.08
    tree.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    source = tree.nodes.new("NodeGroupInput")
    icon = tree.nodes.new("GeometryNodeMeshIcoSphere")
    icon.inputs["Subdivisions"].default_value = 1
    instance = tree.nodes.new("GeometryNodeInstanceOnPoints")
    realize = tree.nodes.new("GeometryNodeRealizeInstances")
    mat = tree.nodes.new("GeometryNodeSetMaterial")
    mat.inputs["Material"].default_value = material
    result = tree.nodes.new("NodeGroupOutput")
    for i, node in enumerate([source, icon, instance, realize, mat, result]):
        node.location = (i * 205 - 500, -140 if node == icon else 100)
    tree.links.new(source.outputs["Geometry"], instance.inputs["Points"])
    tree.links.new(source.outputs["Radius"], icon.inputs["Radius"])
    tree.links.new(icon.outputs["Mesh"], instance.inputs["Instance"])
    tree.links.new(instance.outputs[0], realize.inputs[0])
    tree.links.new(realize.outputs[0], mat.inputs[0])
    tree.links.new(mat.outputs[0], result.inputs[0])
    return tree


def point_object(name, data, collection, node_tree):
    mesh = bpy.data.meshes.new(name + ".xyz")
    xyz = data["xyz"][:, [0, 2, 1]].copy()
    xyz[:, 1] *= -1
    mesh.vertices.add(len(xyz))
    mesh.vertices.foreach_set("co", xyz.ravel())
    mesh.update()
    attr = mesh.color_attributes.new(name="RGB", type="BYTE_COLOR", domain="POINT")
    rgba = np.ones((len(xyz), 4), "f")
    rgba[:, :3] = data["rgb"].astype("f") / 255.0
    attr.data.foreach_set("color_srgb", rgba.ravel())
    mesh.color_attributes.active_color = attr
    if name.startswith("AIRY"):
        sensor = mesh.attributes.new(name="sensor", type="INT", domain="POINT")
        sensor.data.foreach_set("value", data["sensor"].astype(np.int32))
    obj = bpy.data.objects.new(name, mesh)
    obj["point_count"] = len(xyz)
    obj["source"] = "sensor 1 front, 2 rear" if name.startswith("AIRY") else "Image triangulation"
    obj.color = (0.035, 0.75, 0.9, 1)
    collection.objects.link(obj)
    mod = obj.modifiers.new("RGB · 8 mm", "NODES")
    mod.node_group = node_tree


def add_clouds(folder, collections):
    src = read_cloud(folder / "laser.ply", True)
    nodes = glyphs(paint())
    for i, collection in enumerate(collections[:2], start=1):
        point_object(f"AIRY.{i}", src[src["scan"] == i], collection, nodes)
    sparse = read_cloud(folder / "video-points.ply", False)
    point_object("SfM.Video", sparse, collections[2], nodes)


def clip_edge(vertices, axis, edge, side):
    kept = []
    last = vertices[-1]
    for current in vertices:
        was_in = side * (last[axis] - edge) >= 0
        is_in = side * (current[axis] - edge) >= 0
        if was_in != is_in:
            t = (edge - last[axis]) / (current[axis] - last[axis])
            kept.append(last + t * (current - last))
        if is_in:
            kept.append(current)
        last = current
    return kept


def clipped_mesh(mesh, xyz, bounds):
    """Only cut boundary cells. Preserve each face's source index and measured height."""
    vertices = []
    faces = []
    inner = (xyz[:, :, :2] >= bounds[:, 0]) & (xyz[:, :, :2] <= bounds[:, 1])
    for interior, quad in zip(inner.all(axis=(1, 2)), xyz):
        poly = quad
        if not interior:
            for axis, (low, high) in enumerate(bounds):
                poly = clip_edge(poly, axis, low, 1)
                poly = clip_edge(poly, axis, high, -1)
        if len(poly) < 3:
            raise ValueError("Degenerate map cell")
        faces.append(list(range(len(vertices), len(vertices) + len(poly))))
        vertices.extend(poly)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()


def add_grid(path, metadata, collection):
    """Render measured cell tops only, never filling blind spots or inferring solids."""
    size = metadata["grid_m"]
    radians = np.deg2rad(metadata["yawDeg"])
    transform = np.array([[np.sin(radians), np.cos(radians)], [-np.cos(radians), np.sin(radians)]])
    with np.load(path, allow_pickle=False) as source:
        uv = np.stack([source["i"], source["j"]], axis=1)
        grid = (uv + 0.5) * size + [source["ox"], source["oy"]]
        points = grid @ transform.T + [metadata["dy"], -metadata["dx"]]
        heights = source["h"]
    bounds = np.array([metadata["x"], metadata["z"]])
    scene = points * [1, -1]
    inside = np.all((scene >= bounds[:, 0]) & (scene < bounds[:, 1]), axis=1)
    if inside.sum() != metadata["visible"] or not np.isfinite(heights).all():
        raise ValueError("Obstacle grid does not match site registration")
    colors = np.searchsorted(metadata["heightBreaks_m"], heights)
    offsets = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) @ transform.T * size / 2
    for i, rgba in enumerate(metadata["rgba"]):
        idx = np.flatnonzero((colors == i) & inside)
        xyz = np.empty((len(idx), 4, 3), "f")
        xyz[:, :, :2] = points[idx, None, :] + offsets
        xyz[:, :, 2] = heights[idx, None]
        mesh = bpy.data.meshes.new(f"Grid.{i}")
        clipped_mesh(mesh, xyz, np.array([bounds[0], -bounds[1, ::-1]]))
        attr = mesh.attributes.new("source_index", "INT", "FACE")
        attr.data.foreach_set("value", idx.astype(np.int32))
        obj = bpy.data.objects.new(f"Grid.{i}", mesh)
        collection.objects.link(obj)
        obj["source"] = metadata["source"]
        obj["utc"] = metadata["utc"]
        obj["grid_m"] = size
        obj["note"] = metadata["note"]
        material = bpy.data.materials.new(f"Map.{i}")
        material.diffuse_color = (*np.power(np.array(rgba[:3]) / 255.0, 2.2), 1)
        obj.color = material.diffuse_color
        mesh.materials.append(material)
