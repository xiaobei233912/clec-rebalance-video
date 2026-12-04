"""Merge a chapter's photographic and transparent title tracks in Blender VSE."""
import sys
from pathlib import Path

import bpy


def render(directory):
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = 540, 960
    sc.render.resolution_percentage = 100
    sc.render.fps = 30
    sc.render.use_sequencer = True
    sc.sequencer_colorspace_settings.name = "sRGB"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.render.dither_intensity = 0
    ed = sc.sequence_editor_create()
    photo = ed.strips.new_movie("Cycles", str(directory / "photography.mkv"), 1, 1)
    text = ed.strips.new_movie("字幕与公式", str(directory / "typography.mov"), 2, 1)
    text.blend_type = "ALPHA_OVER"
    text.alpha_mode = "STRAIGHT"
    assert photo.frame_duration == text.frame_duration
    sc.frame_start, sc.frame_end = 1, photo.frame_duration
    sc.render.image_settings.media_type = "VIDEO"
    sc.render.image_settings.file_format = "FFMPEG"
    sc.render.ffmpeg.format = "MPEG4"
    sc.render.ffmpeg.codec = "H264"
    sc.render.ffmpeg.constant_rate_factor = "HIGH"
    sc.render.ffmpeg.ffmpeg_preset = "GOOD"
    sc.render.ffmpeg.gopsize = 30
    sc.render.ffmpeg.audio_codec = "NONE"
    sc.render.filepath = str(directory / "picture.mp4")
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    render(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
