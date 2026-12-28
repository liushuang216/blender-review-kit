"""Build the original Little Hop animation and its example review in dist."""

import math
import sys
import tempfile
import zipfile
from pathlib import Path

import bpy
from mathutils import Vector

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import blender_review_kit as kit  # noqa: E402

kit.register()
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "Hop"
scene.frame_end = 96
scene.render.fps = 24
scene.render.resolution_x = 1280
scene.render.resolution_y = 720
scene.render.engine = "BLENDER_WORKBENCH"
scene.render.film_transparent = False
scene.world = bpy.data.worlds.new("Air")
scene.world.color = (0.035, 0.066, 0.121)
bpy.context.preferences.filepaths.save_version = 0
ink = (0.015, 0.038, 0.075, 1)
ocean = (0.037, 0.31, 0.39, 1)
teal = (0.13, 0.86, 0.78, 1)
amber = (1.0, 0.32, 0.027, 1)
lemon = (1.0, 0.75, 0.16, 1)
white = (0.95, 0.93, 0.8, 1)


def part(name, position, size, color, bevel=0.10, parent=None, mode="box"):
    if mode == "round":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=36, ring_count=20)
        bpy.ops.object.shade_smooth()
    elif mode == "disc":
        bpy.ops.mesh.primitive_cylinder_add(vertices=64, depth=2)
    else:
        bpy.ops.mesh.primitive_cube_add()
    o = bpy.context.object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if mode != "round":
        b = o.modifiers.new(name="Rounded", type="BEVEL")
        b.width = bevel
        b.segments = 6
        o.modifiers.new(name="Normals", type="WEIGHTED_NORMAL")
    o.parent = parent
    o.location = position
    o.color = color
    return o


for i, x in enumerate((-3, 3)):
    for j, (r, z, h, col) in enumerate(
        [
            (1.58, -0.83, 0.60, ink),
            (1.60, -0.26, 0.08, teal),
            (1.67, -0.12, 0.12, ocean),
            (1.42, -0.02, 0.03, ink),
            (1.25, -0.005, 0.03, ocean),
        ]
    ):
        part(f"Stage {i}.{j}", (x, 0, z), (r, r, h), col, 0.046, None, "disc")
    for y in (-0.22, 0, 0.22):
        part("Mark", (x, y, 0.03), (0.34, 0.05, 0.02), teal, 0.019)
for x in (-1.7, -1.15, -0.6, -0.05, 0.5, 1.05, 1.60):
    part("Guide", (x, 3.0, 1.7 - 0.26 * x * x), (0.055,) * 3, lemon, mode="round")
bpy.ops.object.empty_add(type="PLAIN_AXES")
hop = bpy.context.object
hop.name = "Pip"
part("Shell", (0, 0, 1.28), (0.82, 0.60, 0.63), amber, 0.32, hop)
part("Visor", (0, -0.48, 1.28), (0.719, 0.19, 0.46), ink, 0.175, hop)
part("Neck", (0, 0, 0.55), (0.49, 0.38, 0.31), white, 0.18, hop)
part("Badge", (0, -0.38, 0.5), (0.115, 0.029, 0.083), ocean, 0.025, hop)
part("Stem", (0, 0, 2.03), (0.047, 0.047, 0.20), ink, 0.03, hop)
part("Beacon", (0, 0, 2.255), (0.153,) * 3, teal, parent=hop, mode="round")
for side in (-1, 1):
    part("Socket", (0.81 * side, 0, 1.28), (0.12, 0.29, 0.29), white, 0.105, hop)
    part("Eye", (0.305 * side, -0.67, 1.34), (0.078, 0.032, 0.155), teal, parent=hop, mode="round")
    part("Foot", (0.31 * side, -0.055, 0.172), (0.213, 0.35, 0.145), ink, 0.11, hop)
    a = part("Paddle", (0.64 * side, 0, 0.58), (0.16, 0.21, 0.32), lemon, 0.14, hop)
    a.rotation_euler.y = side * 0.57
for f, x, z, s, tilt in [
    (1, -3, 0, 1, 0),
    (12, -3, 0, 1, 0),
    (19, -3, 0, 0.72, 12),
    (22, -3, 0, 1.05, 10),
    (28, -1.5, 1.42, 1.0, 5),
    (34, 0, 1.9, 1, 0),
    (40, 1.5, 1.42, 1, -5),
    (46, 3, 0, 1, -9),
    (49, 3, 0, 0.74, 3),
    (56, 3, 0, 1.08, 0),
    (63, 3, 0, 1, 0),
    (96, 3, 0, 1, 0),
]:
    hop.location = (x, 0, z)
    hop.rotation_euler.y = math.radians(tilt)
    hop.scale = (1 / math.sqrt(s), 1 / math.sqrt(s), s)
    for channel in ("location", "rotation_euler", "scale"):
        hop.keyframe_insert(data_path=channel, frame=f)
bpy.ops.object.camera_add(location=(4, -20, 7.5))
cam = bpy.context.object
cam.name = "Side"
scene.camera = cam
cam.data.type = "ORTHO"
cam.data.ortho_scale = 12.4
cam.rotation_euler = (Vector((0, 0, 1.6)) - cam.location).to_track_quat("-Z", "Y").to_euler()
bpy.ops.object.select_all(action="DESELECT")
hop.select_set(True)
bpy.context.view_layer.objects.active = hop
area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
space = area.spaces.active
space.overlay.show_overlays = False
space.show_gizmo = False
space.show_region_ui = True
for sh in [scene.display.shading, space.shading]:
    sh.color_type = "OBJECT"
    sh.light = "STUDIO"
    sh.studio_light = "paint.sl"
    sh.show_cavity = True
    sh.background_type = "WORLD"
space.region_3d.view_location = (1.15, 0, 1.85)
space.region_3d.view_distance = 9.9
space.region_3d.view_rotation = cam.rotation_euler.to_quaternion()
space.region_3d.view_perspective = "ORTHO"
scene.frame_set(34)
view = kit.ui.hud.capture(bpy.context)
dest = root / "dist"
dest.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as td:
    file = Path(td) / "Little-Hop.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(file))
    kit.store.create(
        "起跳到落地略显平。将 F34 的高度从 1.9 提到 2.6，落点和时间不变。",
        22,
        46,
        34,
        view,
        hop.name,
    )
    kit.store.create("落地时再多缓冲一点。", 46, 56, 49, view, hop.name)
    kit.store.respond(2, "已调整落地时的压缩幅度，请循环检查。", "agent", "review")
    kit.store.create("结尾保持这个站姿。", 63, 96, 74, view, hop.name)
    kit.store.respond(3, "站姿已确认。", "human", "done")
    with kit.store.edit() as d:
        d["notes"][0]["ink"] = [dict(kind="arrow", points=[[0.493, 0.612], [0.529, 0.742]])]
    kit.api.save()
    with zipfile.ZipFile(dest / "little-hop-demo.zip", "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.write(file, file.name)
    (dest / "Little-Hop.blend").write_bytes(file.read_bytes())
