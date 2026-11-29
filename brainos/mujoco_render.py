"""Pictures of a MuJoCo simulation (issue #96, docs/SIM_REALISM.md).

Two renderers draw the same model:

* ``filament`` — MuJoCo's physically based renderer (the ``mujoco-studio`` package): image-based light from
  the sky, soft sun shadows, ambient occlusion, bloom, filmic tone mapping, and materials with colour,
  normal and occlusion/roughness/metal maps. This is what the app ships since issue #96.
* ``classic`` — the fixed-function OpenGL renderer of ``mujoco-core``. Used when the Filament package is
  not installed or cannot start on this computer; the picture then looks as it did before #96.

:class:`Picture` hides the difference: ``Picture(model, height, width).render(data, camera)`` returns an
``height × width × 3`` uint8 array. One :class:`Picture` belongs to the thread that made it.

This module imports MuJoCo. It is only imported inside the simulation's own process (``mujoco_body``) and
the checking tool (``mujoco_tool``), never by the console's backend.
"""
import os

import numpy as np

FILAMENT, CLASSIC = 'filament', 'classic'
RENDERER_ENV = 'NEUXMIND_SIM_RENDERER'          # "classic" forces the old renderer (a computer where Filament misbehaves)
CLASSIC_SUN = 0.55
WARM_UP_FRAMES = 3                              # the first frames come before every texture and shadow map is there


def _filament(model, height, width):
    import mujoco
    import mujoco.studio                        # noqa: F401  makes mujoco.mjrf importable
    import mujoco.studio.window                 # noqa: F401  registers where the renderer's own materials are read from
    from mujoco import mjrf
    from mujoco.rendering.filament import renderer as filament_renderer

    context = mjrf.Context(mjrf.ContextConfig(graphics_api=mjrf.GraphicsApi.GRAPHICS_API_OPENGL))
    renderer = filament_renderer.Renderer(context)
    scene = renderer.scene('world')
    scene.configure_from_model(model)
    resources = mjrf.ModelResources(context, model)
    lights = mjrf.ModelLights(scene, resources)
    renderables = mjrf.ModelRenderables(scene, resources)
    pixels = np.zeros((height, width, 3), dtype=np.uint8)
    renderer.target('out', pixels)
    eye = mujoco.MjvScene(model, 1)             # only its camera is used: mjv_updateCamera adds no shapes
    view = filament_renderer.View(scene='world', target='out')
    keep = (context, resources)                 # these must outlive the closure's other objects

    def draw(data, camera):
        lights.update(data)
        renderables.update(data)
        mujoco.mjv_updateCamera(model, data, camera, eye)
        view.camera = eye.camera[0]
        renderer.render([view])
        return pixels.copy()

    draw.keep = keep
    return draw


def _classic(model, height, width):
    import mujoco
    renderer = mujoco.Renderer(model, height, width)
    sun = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_LIGHT, 'sun')
    if sun >= 0 and not getattr(model, '_nx_classic_light', False):
        # The scene's sun is authored for the physical renderer (full colour, brightness in lux). The classic one adds
        # it to its headlight and would wash the picture out: there it shines as it did before issue #96.
        model.light_diffuse[sun] = np.minimum(model.light_diffuse[sun], 1.0) * CLASSIC_SUN
        try:
            model._nx_classic_light = True
        except AttributeError:
            pass

    def draw(data, camera):
        renderer.update_scene(data, camera)
        return renderer.render()

    return draw


class Picture:
    """An off-screen picture of ``model``. ``kind`` says which renderer draws it; ``note`` why it is the
    classic one when Filament was wanted."""

    def __init__(self, model, height, width, prefer=None):
        prefer = prefer or os.environ.get(RENDERER_ENV) or FILAMENT
        self.kind, self.note, self._frames = CLASSIC, '', 0
        self._draw = None
        if prefer != CLASSIC:
            try:
                self._draw = _filament(model, height, width)
                self.kind = FILAMENT
            except Exception as exc:            # not installed, or no graphics it can use: the classic picture is still a picture
                self.note = f'{type(exc).__name__}: {str(exc)[:160]}'
        if self._draw is None:
            self._draw = _classic(model, height, width)

    def render(self, data, camera):
        """The picture of ``data`` seen from ``camera`` (an ``MjvCamera``)."""
        if self.kind == FILAMENT and self._frames == 0:
            for _ in range(WARM_UP_FRAMES):
                self._draw(data, camera)
        self._frames += 1
        return self._draw(data, camera)


def clear_distance(model, data, camera, wanted, nearest=1.2, skip=0.3):
    """How far back the camera can sit from what it looks at before a wall or a prop of the scene comes between
    them (at most ``wanted``). Only the scene's visible shapes count, not the robot (``mujoco_look.LOOK_GROUP``).
    What stands within ``skip`` metres of the point looked at does not count: it is part of what is being looked at
    (the box the robot pushes; the column in the middle of the hall)."""
    import math

    import mujoco
    from .mujoco_look import LOOK_GROUP
    azimuth, elevation = math.radians(camera.azimuth), math.radians(camera.elevation)
    back = np.array([-math.cos(elevation) * math.cos(azimuth), -math.cos(elevation) * math.sin(azimuth), -math.sin(elevation)])
    start = np.array(camera.lookat, dtype=np.float64) + np.array([0.0, 0.0, 0.25]) + back * skip
    groups = np.zeros(6, dtype=np.uint8)
    groups[LOOK_GROUP] = 1
    hit = mujoco.mj_ray(model, data, start, back, groups, 1, -1, np.zeros(1, dtype=np.int32))
    if hit < 0 or skip + hit >= wanted:
        return wanted
    return max(nearest, skip + hit - 0.2)


SOUTH = (90.0, 65.0, 115.0, 40.0, 140.0, 0.0, 180.0, 270.0)    # camera to the south first: scenes are built open to the south
LOOKS = (-22.0, -30.0, -38.0, -48.0, -60.0)                      # then from higher up, over what stands in the way


def aim(model, data, camera, wanted, azimuths=SOUTH, elevations=LOOKS, skip=1.5):
    """Turn the camera to the first direction from which the whole ``wanted`` distance is free — the lowest look
    first, from the south first — or else to the one with the longest free view, and set its distance to that."""
    best = None
    for elevation in elevations:
        for azimuth in azimuths:
            camera.azimuth, camera.elevation = azimuth, elevation
            free = clear_distance(model, data, camera, wanted, skip=min(skip, wanted / 3.0))
            if best is None or free > best[2] + 1e-6:
                best = (azimuth, elevation, free)
            if free >= wanted:
                camera.distance = free
                return best
    camera.azimuth, camera.elevation, camera.distance = best
    return best


def available():
    """Whether the Filament renderer's package is installed (not whether this computer can run it)."""
    import importlib.util
    try:
        return importlib.util.find_spec('mujoco.studio') is not None
    except (ImportError, ValueError):
        return False
