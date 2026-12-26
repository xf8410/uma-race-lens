#!/usr/bin/env python3
"""Render basic Blender preview stills of an imported official course GLB.

Run:
  blender -b --python track_model/course722/render_course_preview.py -- \
    --glb /path/tokyo-course-daytime.glb \
    --centerline /path/an_pos_race10006_00_1600_00_0_0.centerline.json \
    --out-dir /path/preview --width 1280 --height 720 --samples 16

The script only verifies visual integrity (UV/alpha/transform orientation); it is
not a reproduction of the official Cygames shader.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

# Blender's glTF importer maps Unity/glTF Y-up (x,y,z) to Blender Z-up (x,-z,y).
def u2b(p):
    return Vector((p[0], -p[2], p[1]))


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--glb", required=True)
    parser.add_argument("--centerline", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--engine", default="CYCLES")
    return parser.parse_args(argv)


def scene_bounds():
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    n_mesh = 0
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        n_mesh += 1
        for corner in obj.bound_box:
            p = obj.matrix_world @ Vector(corner)
            lo.x, lo.y, lo.z = min(lo.x, p.x), min(lo.y, p.y), min(lo.z, p.z)
            hi.x, hi.y, hi.z = max(hi.x, p.x), max(hi.y, p.y), max(hi.z, p.z)
    return lo, hi, n_mesh


def look_at(camera, target):
    direction = Vector(target) - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def add_camera(name, loc, target=None, ortho_scale=None, lens=38):
    cam_data = bpy.data.cameras.new(name)
    cam = bpy.data.objects.new(name, cam_data)
    bpy.context.collection.objects.link(cam)
    cam.location = Vector(loc)
    if ortho_scale is not None:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = float(ortho_scale)
    else:
        cam_data.lens = lens
    if target is not None:
        look_at(cam, target)
    return cam


def configure_scene(args):
    scene = bpy.context.scene
    scene.render.engine = args.engine
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    if args.engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = args.samples
        scene.cycles.max_bounces = 2
        scene.cycles.diffuse_bounces = 1
        scene.cycles.glossy_bounces = 1
        scene.cycles.use_denoising = False
    world = bpy.data.worlds.new("World") if not bpy.data.worlds else bpy.data.worlds[0]
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.035, 0.045, 0.06, 1.0)
        bg.inputs[1].default_value = 0.8


def add_sun():
    light_data = bpy.data.lights.new("Sun", type="SUN")
    light_data.energy = 3.5
    light_data.angle = math.radians(8)
    light = bpy.data.objects.new("Sun", light_data)
    bpy.context.collection.objects.link(light)
    light.rotation_euler = (math.radians(35), math.radians(15), math.radians(30))
    return light


def main():
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=args.glb)
    configure_scene(args)
    add_sun()
    lo, hi, n_mesh = scene_bounds()
    center = (lo + hi) * 0.5
    span_x = hi.x - lo.x
    span_y = hi.y - lo.y
    span_z = hi.z - lo.z
    print(json.dumps({
        "meshes": n_mesh,
        "bounds_blender": {"min": list(lo), "max": list(hi), "size": [span_x, span_y, span_z]},
    }, ensure_ascii=False))

    # 1) Orthographic top view in Blender Z-up.
    top = add_camera("TopCamera", (center.x, center.y, hi.z + 300.0),
                     target=center, ortho_scale=max(span_x, span_y) * 1.05)
    bpy.context.scene.camera = top
    bpy.context.scene.render.filepath = str(out_dir / "top-ortho.png")
    bpy.ops.render.render(write_still=True)

    # 2) Start-line perspective: eye 3m above first lane sample, look 30m ahead.
    doc = json.loads(Path(args.centerline).read_text(encoding="utf-8"))
    samples = doc["samples"]
    p0 = samples[0]["position"]
    p1 = samples[min(25, len(samples) - 1)]["position"]
    eye = u2b(p0) + Vector((0.0, 0.0, 3.0))
    target = u2b(p1) + Vector((0.0, 0.0, 0.6))
    start = add_camera("StartCamera", eye, target=target, lens=30)
    bpy.context.scene.camera = start
    bpy.context.scene.render.filepath = str(out_dir / "start-view.png")
    bpy.ops.render.render(write_still=True)

    print(json.dumps({
        "top": str(out_dir / "top-ortho.png"),
        "start": str(out_dir / "start-view.png"),
        "start_eye_blender": list(eye),
        "start_target_blender": list(target),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()