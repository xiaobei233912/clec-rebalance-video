"""Blender VSE: combine the rendered RGB plate and the editable RGBA type pass.

blender -b -t 4 --factory-startup --python-exit-code 1 -P overlay/composite.py -- 01 02 03 04 05
"""

import sys
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[1]


def composite(frame_id, version=""):
    output = ROOT / "deliverables" / version / "stills"
    output.mkdir(exist_ok=True, parents=True)
    scene = bpy.context.scene
    scene.sequence_editor_clear()
    editor = scene.sequence_editor_create()
    for channel, folder in enumerate(("composite", "type"), start=1):
        path = ROOT / "work" / version / folder / f"{frame_id}.png"
        if not path.is_file():
            raise FileNotFoundError(path)
        strip = editor.strips.new_image(folder, str(path), channel, frame_start=1)
        if (strip.elements[0].orig_width, strip.elements[0].orig_height) != (1080, 1920):
            raise ValueError(f"Expected a full-size 1080 × 1920 pass: {path}")
        strip.blend_type = "REPLACE" if channel == 1 else "ALPHA_OVER"
        strip.alpha_mode = "STRAIGHT"

    scene.render.use_sequencer = True
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1920
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    # The plate already includes its photographic view transform. Composite and
    # export in the display space used to rasterize the specified caption colors.
    scene.sequencer_colorspace_settings.name = "sRGB"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.dither_intensity = 0
    scene.render.filepath = str(output / f"{frame_id}.png")
    scene.frame_set(1)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    frame_ids = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    version = ""
    if "--v2" in frame_ids:
        frame_ids.remove("--v2")
        version = "v2"
    for frame_id in frame_ids or ("01", "02", "03", "04", "05"):
        composite(frame_id, version)
