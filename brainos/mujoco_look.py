"""What a simulation environment looks like (issue #96, docs/SIM_REALISM.md).

``mujoco_build`` compiles the robot and the physics; this module adds the scene to the MuJoCo model:
the sky and the light it gives, the sun, the floor, the scene's objects and its props, each with real
materials when the scene names an asset of the catalogue and that asset is on this computer.

Everything has a plainer stand-in, so a scene always builds:

==================  ===========================================  ==================================
the scene names      when the asset is there                       when it is not
==================  ===========================================  ==================================
``sky``              the panorama as background and ambient light,  a blue gradient sky, a default sun
                     a sun where its brightest point is
``floor.surface``    the material, tiled at its real size           a quiet one-metre grid
object ``surface``   the material on a box, tiled at real size      the object's ``color``
a prop               the model with its maps; one convex shape      a box of the model's size
                     around it collides
==================  ===========================================  ==================================

What was replaced is returned in ``missing`` and ends up on the page.

Shapes that collide keep the names the body looks for (``object/<name>``, ``floor``). What is only looked
at is in geom group :data:`LOOK_GROUP`; the hidden collision shapes are in group 3, as the robot's are.

This module imports MuJoCo and numpy: simulation processes only.
"""
import json
import math
import os
from pathlib import Path

import mujoco
import numpy as np

from . import sim_asset_prepare, sim_assets

LOOK_GROUP = 2                      # what the camera's line of sight is tested against (mujoco_render.aim)
HIDDEN_GROUP = 3
OBJECT_BITS, FLOOR_BITS = (2, 3), (2, 2)          # (contype, conaffinity), as in mujoco_build
ROLE = mujoco.mjtTextureRole
SKY_LUX = 30000.0                   # the ambient light of the sky
SUN_LUX = (20000.0, 110000.0)       # the sun: under an overcast sky … on a clear day
EXPOSURE = -1.5
APRON = 60.0                        # metres of ground drawn beyond the floor, so the horizon is not an edge
DEFAULT_SUN = (0.42, -0.35, 0.84)
FALLBACK_PROP = [0.56, 0.52, 0.47, 1.0]
PLACE_RGBA = [0.15, 0.55, 0.95, 0.75]
THIN = 0.03                         # a prop thinner than this collides as a box, not as the hull of its points
FLAT = 0.05                         # a fixed box whose top is no higher than this is a marking on the floor: nothing collides with it
FLAGS = (('cg.exposure', [EXPOSURE]), ('cg.contrast', [1.12]), ('cg.saturation', [1.1]), ('bloom.enabled', [1]), ('bloom.strength', [0.06]),
         ('fog.enabled', [1]), ('fog.distance', [35.0]), ('fog.density', [0.004]), ('fog.height', [0.0]),
         ('fog.height_falloff', [0.15]), ('fog.maximum_opacity', [0.35]), ('fog.color', [0.80, 0.86, 0.93]))
TEXT_FLAGS = (('cg.tone_mapping', 'aces'), ('bloom.quality', 'high'))


def _rgba(color):
    return [int(color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)] + [1.0]


def _yaw_quat(yaw):
    return [math.cos(yaw / 2.0), 0.0, 0.0, math.sin(yaw / 2.0)]


class Look:
    """Adds one scene to ``spec``. ``assets_root`` is ``<workspace>/sim-assets`` or ``None`` (no assets at all)."""

    def __init__(self, spec, assets_root):
        self.spec, self.root = spec, Path(assets_root) if assets_root else None
        self.missing = []                           # [{'kind', 'id', 'name', 'error'}]
        self._assets = {}
        self._materials = {}
        self._meshes = {}
        self._count = 0
        self.markings = False

    # ------------------------------------------------------------ assets
    def asset(self, kind, asset_id):
        """``(folder, meta)`` of a prepared asset, or ``None`` (and one line in ``missing``)."""
        key = (kind, asset_id)
        if key not in self._assets:
            found = None
            try:
                if self.root is None:
                    raise sim_asset_prepare.PrepareError('这次运行没有素材文件夹')
                found = sim_asset_prepare.prepare(self.root, kind, asset_id)
                if kind == 'props':
                    found = self._checked(found)
            except sim_asset_prepare.PrepareError as exc:
                self.missing.append({'kind': kind, 'id': asset_id, 'error': str(exc),
                                     'name': (sim_assets.get(kind, asset_id) or {}).get('name') or asset_id})
            self._assets[key] = found
        return self._assets[key]

    @staticmethod
    def _checked(found):
        """A prop MuJoCo cannot compile on its own (a part with no volume, a hull that will not close) is found
        out once, here, and not when it takes a whole scene down with it."""
        folder, meta = found
        if 'compiles' not in meta:
            trial = mujoco.MjSpec()
            trial.compiler.balanceinertia = True
            trial.compiler.boundmass, trial.compiler.boundinertia = 0.001, 1e-6
            try:
                Look(trial, None)._prop_geoms(trial.worldbody.add_body(name='trial'), 'trial', folder, meta, 1.0, 1.0)
                trial.compile()
                meta = {**meta, 'compiles': True}
            except (ValueError, RuntimeError, TypeError) as exc:
                meta = {**meta, 'compiles': False, 'compile_error': str(exc)[:200]}
            part = folder / (sim_assets.READY_FILE + f'.{os.getpid()}.part')         # whole or not at all: others read it meanwhile
            part.write_text(json.dumps(meta), encoding='utf-8')
            os.replace(part, folder / sim_assets.READY_FILE)
        if not meta['compiles']:
            raise sim_asset_prepare.PrepareError('MuJoCo 建不出这个模型：' + meta.get('compile_error', ''))
        return folder, meta

    def _name(self, prefix):
        self._count += 1
        return f'{prefix}{self._count}'

    def _texture(self, path, linear=False):
        texture = self.spec.add_texture(name=self._name('tex'), type=mujoco.mjtTexture.mjTEXTURE_2D, file=str(path))
        if linear:
            texture.colorspace = mujoco.mjtColorSpace.mjCOLORSPACE_LINEAR
        return texture.name

    def _mapped(self, folder, maps, rgba=None, metallic=1.0, roughness=1.0):
        """A material from colour / normal / occlusion-roughness-metal maps (any of them may be absent)."""
        material = self.spec.add_material(name=self._name('mat'))
        if maps.get('diff'):
            material.textures[ROLE.mjTEXROLE_RGB] = self._texture(folder / maps['diff'])
        elif rgba:
            material.rgba = rgba
        if maps.get('nor'):
            material.textures[ROLE.mjTEXROLE_NORMAL] = self._texture(folder / maps['nor'], True)
        if maps.get('arm'):
            material.textures[ROLE.mjTEXROLE_ORM] = self._texture(folder / maps['arm'], True)
            material.metallic, material.roughness = 1.0, 1.0
        else:
            material.metallic, material.roughness = max(0.0, min(1.0, metallic)), max(0.05, min(1.0, roughness))
        return material

    def surface(self, asset_id):
        """``(material name, [tile x, tile y])`` of a surface asset, or ``None``."""
        key = ('surface', asset_id)
        if key not in self._materials:
            found = self.asset('surfaces', asset_id)
            if found is None:
                self._materials[key] = None
            else:
                folder, meta = found
                material = self._mapped(folder, {'diff': 'diff.png', 'nor': 'nor.png', 'arm': 'arm.png'})
                self._materials[key] = (material.name, [float(v) for v in meta['tile']], material)
        return self._materials[key]

    def paint(self, rgba, roughness=0.6):
        key = ('paint', tuple(round(c, 3) for c in rgba), roughness)
        if key not in self._materials:
            material = self.spec.add_material(name=self._name('mat'), rgba=rgba)
            material.metallic, material.roughness = 0.0, roughness
            self._materials[key] = material.name
        return self._materials[key]

    # ------------------------------------------------------------ light
    def sky(self, scene):
        spec, world = self.spec, self.spec.worldbody
        found = self.asset('skies', scene['sky']) if scene.get('sky') else None
        texture = spec.add_texture(name='sky', type=mujoco.mjtTexture.mjTEXTURE_SKYBOX)
        direction, tint, strength = DEFAULT_SUN, [1.0, 0.96, 0.90], 0.75
        if found is not None:
            folder, meta = found
            texture.cubefiles = [str(folder / f'{face}.png') for face in sim_asset_prepare.FACES]
            direction, tint, strength = meta['sun'], meta['sun_tint'], float(meta['sun_strength'])
        else:
            texture.builtin = mujoco.mjtBuiltin.mjBUILTIN_GRADIENT
            texture.rgb1, texture.rgb2 = [0.80, 0.87, 0.96], [0.36, 0.54, 0.82]
            texture.width, texture.height = 256, 1536
        norm = math.sqrt(sum(v * v for v in direction)) or 1.0
        sx, sy, sz = (v / norm for v in direction)
        sun = world.add_light(name='sun', pos=[sx * 40, sy * 40, sz * 40], dir=[-sx, -sy, -sz], diffuse=list(tint))
        sun.type = mujoco.mjtLightType.mjLIGHT_DIRECTIONAL
        sun.castshadow = True
        sun.intensity = SUN_LUX[0] + (SUN_LUX[1] - SUN_LUX[0]) * max(0.0, min(1.0, strength))
        sun.bulbradius = 0.6
        ambient = world.add_light(name='sky', pos=[0, 0, 10])
        ambient.type = mujoco.mjtLightType.mjLIGHT_IMAGE
        ambient.texture = 'sky'
        ambient.castshadow = False
        ambient.diffuse = [0.0, 0.0, 0.0]           # the classic renderer has no image light: there it adds nothing
        ambient.intensity = SKY_LUX
        spec.visual.headlight.ambient = [0.42, 0.42, 0.42]       # the classic renderer's even daylight, as before #96
        spec.visual.headlight.diffuse = [0.35, 0.35, 0.35]
        spec.visual.quality.shadowsize = 4096
        spec.visual.map.znear = 0.005
        for name, value in FLAGS:
            spec.add_numeric(name='filament.' + name, data=value, size=len(value))
        for name, value in TEXT_FLAGS:
            spec.add_text(name='filament.' + name, data=value)

    # ------------------------------------------------------------ floor
    def floor(self, scene):
        world = self.spec.worldbody
        fx, fy = scene['floor']['size']
        floor = world.add_geom(type=mujoco.mjtGeom.mjGEOM_PLANE, size=[fx, fy, 0.1], name='floor', rgba=[1.0, 1.0, 1.0, 1.0],
                               contype=FLOOR_BITS[0], conaffinity=FLOOR_BITS[1])
        surface = self.surface(scene['floor']['surface']) if scene['floor'].get('surface') else None
        if surface is not None:
            _name, tile, _shared = surface             # the floor has a material of its own: its repeat is the floor's size,
            material = self._mapped(*self._surface_files(scene['floor']['surface']))      # a wall of the same surface keeps 1
            material.texrepeat = [2 * fx / tile[0], 2 * fy / tile[1]]
            floor.material = material.name
            beyond = self._mapped(*self._surface_files(scene['floor']['surface']))
            beyond.texrepeat = [2 * (max(fx, fy) + APRON) / tile[0], 2 * (max(fx, fy) + APRON) / tile[1]]
            apron = beyond.name
        else:
            grid = self.spec.add_texture(name='grid', type=mujoco.mjtTexture.mjTEXTURE_2D, builtin=mujoco.mjtBuiltin.mjBUILTIN_CHECKER,
                                         rgb1=[0.66, 0.67, 0.66], rgb2=[0.60, 0.62, 0.61], width=256, height=256)
            material = self.spec.add_material(name='grid', texrepeat=[fx, fy])
            material.textures[ROLE.mjTEXROLE_RGB] = grid.name
            material.metallic, material.roughness = 0.0, 0.8
            floor.material = 'grid'
            apron = self.paint([0.60, 0.61, 0.60, 1.0], 0.9)
        size = max(fx, fy) + APRON
        world.add_geom(type=mujoco.mjtGeom.mjGEOM_PLANE, size=[size, size, 0.1], pos=[0, 0, -0.004], material=apron,
                       contype=0, conaffinity=0, group=0)

    def _surface_files(self, asset_id):
        folder, _meta = self.asset('surfaces', asset_id)
        return folder, {'diff': 'diff.png', 'nor': 'nor.png', 'arm': 'arm.png'}

    # ------------------------------------------------------------ objects
    def _box_mesh(self, size, tile):
        """A box whose faces carry the material at its real size (MuJoCo's own box stretches one picture per face)."""
        key = ('box', tuple(size), tuple(tile))
        if key in self._meshes:
            return self._meshes[key]
        hx, hy, hz = (v / 2.0 for v in size)
        vertices, normals, coords, faces = [], [], [], []
        for normal, u_axis, v_axis in (((1, 0, 0), (0, 1, 0), (0, 0, 1)), ((-1, 0, 0), (0, -1, 0), (0, 0, 1)),
                                       ((0, 1, 0), (-1, 0, 0), (0, 0, 1)), ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
                                       ((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (1, 0, 0), (0, -1, 0))):
            n, u, v = np.array(normal, float), np.array(u_axis, float), np.array(v_axis, float)
            half = np.array([hx, hy, hz])
            centre, du, dv = n * half, u * abs(u @ half), v * abs(v @ half)
            start = len(vertices)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                point = centre + a * du + b * dv
                vertices.append(point)
                normals.append(n)
                coords.append([(a * abs(u @ half) + abs(u @ half)) / tile[0], (b * abs(v @ half) + abs(v @ half)) / tile[1]])
            faces += [[start, start + 1, start + 2], [start, start + 2, start + 3]]
        mesh = self.spec.add_mesh(name=self._name('box'))
        mesh.uservert = np.array(vertices, dtype=np.float32).ravel()
        mesh.usernormal = np.array(normals, dtype=np.float32).ravel()
        mesh.usertexcoord = np.array(coords, dtype=np.float32).ravel()
        mesh.userface = np.array(faces, dtype=np.int32).ravel()
        self._meshes[key] = mesh.name
        return mesh.name

    def object(self, item):
        world = self.spec.worldbody
        body = world.add_body(name='object/' + item['name'], pos=item['pos'], quat=_yaw_quat(item['yaw']))
        half = [v / 2.0 for v in item['size']]
        shape = item['shape']
        if shape == 'box':
            kind, size = mujoco.mjtGeom.mjGEOM_BOX, half
        elif shape == 'sphere':
            kind, size = mujoco.mjtGeom.mjGEOM_SPHERE, [item['size'][0], 0, 0]
        else:
            kind = mujoco.mjtGeom.mjGEOM_CYLINDER if shape == 'cylinder' else mujoco.mjtGeom.mjGEOM_CAPSULE
            size = [item['size'][0], half[1], 0]
        geom = body.add_geom(type=kind, size=size, name='object/' + item['name'], rgba=_rgba(item['color']),
                             contype=OBJECT_BITS[0], conaffinity=OBJECT_BITS[1], group=LOOK_GROUP)
        geom.friction = [1.0, 0.01, 0.001]
        if self.markings and shape == 'box' and not item['movable'] and item['pos'][2] + half[2] <= FLAT:
            geom.name, geom.contype, geom.conaffinity = '', 0, 0          # a lane line, a mat: seen, not felt, not reported
        surface = self.surface(item['surface']) if item.get('surface') else None
        if surface is None:
            geom.material = self.paint(_rgba(item['color']))
        elif shape == 'box':
            geom.group = HIDDEN_GROUP               # the box collides; the mesh with the tiled material is what is seen
            body.add_geom(type=mujoco.mjtGeom.mjGEOM_MESH, meshname=self._box_mesh(item['size'], surface[1]), material=surface[0],
                          contype=0, conaffinity=0, density=0, group=LOOK_GROUP)
        else:
            geom.material = surface[0]
            geom.rgba = [1.0, 1.0, 1.0, 1.0]
        if item['movable']:
            body.add_freejoint()
            geom.mass = item['mass']

    # ------------------------------------------------------------ props
    def _prop_geoms(self, body, name, folder, meta, scale, mass):
        key = ('prop', str(folder), scale)
        if key not in self._meshes:
            parts = []
            for part in meta['parts']:
                mesh = self.spec.add_mesh(name=self._name('mesh'), file=str(folder / part['obj']), scale=[scale] * 3)
                mesh.inertia = mujoco.mjtMeshInertia.mjMESH_INERTIA_SHELL       # a flat part (a label, a sheet) has no volume
                material = self._mapped(folder, part, part.get('rgba'), part.get('metallic', 1.0), part.get('roughness', 1.0))
                parts.append((mesh.name, material.name))
            hull = None
            if min(meta['size']) >= THIN:           # a sheet or a panel has no hull to close: a box of its size collides instead
                hull = self.spec.add_mesh(name=self._name('hull'), scale=[scale] * 3)
                hull.uservert = np.frombuffer((folder / 'hull.f32').read_bytes(), dtype='<f4').copy()
                hull = hull.name
            self._meshes[key] = (parts, hull)
        parts, hull = self._meshes[key]
        if hull is None:
            half = [max(v * scale, THIN) / 2.0 for v in meta['size']]
            solid = body.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=half, pos=[0.0, 0.0, half[2]], name='object/' + name,
                                  contype=OBJECT_BITS[0], conaffinity=OBJECT_BITS[1], group=HIDDEN_GROUP, mass=mass)
        else:
            solid = body.add_geom(type=mujoco.mjtGeom.mjGEOM_MESH, meshname=hull, name='object/' + name, rgba=[0.5, 0.5, 0.5, 1.0],
                                  contype=OBJECT_BITS[0], conaffinity=OBJECT_BITS[1], group=HIDDEN_GROUP, mass=mass)
        solid.friction = [1.0, 0.01, 0.001]
        for mesh, material in parts:
            body.add_geom(type=mujoco.mjtGeom.mjGEOM_MESH, meshname=mesh, material=material, contype=0, conaffinity=0,
                          density=0, group=LOOK_GROUP)

    def prop(self, item):
        world = self.spec.worldbody
        found = self.asset('props', item['asset'])
        mass = item.get('mass', 1.0)
        if found is not None:
            folder, meta = found
            body = world.add_body(name='object/' + item['name'], pos=[item['pos'][0], item['pos'][1], item['pos'][2] + 0.002],
                                  quat=_yaw_quat(item['yaw']))
            self._prop_geoms(body, item['name'], folder, meta, item['scale'], mass)
        else:
            width, depth, height = (v * item['scale'] for v in sim_assets.get('props', item['asset'])['size'])
            body = world.add_body(name='object/' + item['name'], pos=[item['pos'][0], item['pos'][1], item['pos'][2] + height / 2.0],
                                  quat=_yaw_quat(item['yaw']))
            geom = body.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[width / 2.0, depth / 2.0, height / 2.0], name='object/' + item['name'],
                                 material=self.paint(FALLBACK_PROP), contype=OBJECT_BITS[0], conaffinity=OBJECT_BITS[1],
                                 group=LOOK_GROUP, mass=mass)
            geom.friction = [1.0, 0.01, 0.001]
        if item['movable']:
            body.add_freejoint()

    # ------------------------------------------------------------ all of it
    def add(self, scene):
        from . import mujoco_scene
        self.markings = scene.get('schema') == mujoco_scene.SCHEMA_V2      # a scene of the first version keeps its low kerbs solid
        self.sky(scene)
        self.floor(scene)
        for item in scene['objects']:
            self.object(item)
        for item in scene.get('props', []):
            self.prop(item)
        for place in scene['places']:
            self.spec.worldbody.add_site(name='place/' + place['name'], pos=[place['x'], place['y'], 0.006], size=[0.16, 0.004, 0.0],      # a cylinder's radius and half height
                                         type=mujoco.mjtGeom.mjGEOM_CYLINDER, rgba=PLACE_RGBA)
        return self.missing
