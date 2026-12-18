"""Render Blender review views. Does not save or change the engineering file."""

from pathlib import Path
import sys

import bpy


ROOT = Path(__file__).resolve().parents[1]
bpy.ops.wm.open_mainfile(filepath=str(ROOT / "dist/Twin.blend"), load_ui=True, use_scripts=False)
scene = bpy.context.scene
scene.render.image_settings.file_format = "PNG"
scene.render.resolution_percentage = 50
scene.cycles.samples = 4
scene.cycles.use_denoising = True


def layer_proof():
    scene.frame_set(31)
    layers = bpy.context.view_layer.layer_collection.children
    for label, layers_on in [("labels", [1, 4, 5, 13]), ("laser", [4, 6, 7, 8]), ("grid", [4, 11])]:
        for layer in layers:
            enabled = int(layer.name[:2]) in layers_on + [10]
            layer.hide_viewport = not enabled
            layer.collection.hide_render = not enabled
        bpy.context.view_layer.update()
        scene.render.filepath = str(ROOT / f"qa/blend-{label}.png")
        bpy.ops.render.render(write_still=True)


frames = [1, 31, 61, 91]
render_full = "--full" in sys.argv
if "--layers" in sys.argv:
    layer_proof()
    frames = []
elif render_full:
    frames = [1]
    scene.render.resolution_percentage = 100
    scene.cycles.samples = 18
elif "--" in sys.argv:
    frames = [int(f) for f in sys.argv[sys.argv.index("--") + 1 :]]
if not set(frames).issubset({1, 31, 61, 91}):
    raise ValueError("Expected timeline camera cuts")
for frame in frames:
    scene.frame_set(frame)
    scene.render.filepath = str(ROOT / f"qa/blend-{frame}.png")
    if render_full:
        scene.render.filepath = str(ROOT / "dist/overview.png")
    bpy.ops.render.render(write_still=True)
