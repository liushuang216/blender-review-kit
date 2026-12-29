"""Viewport drawing in region space. The timeline never inserts scene markers."""

import math
from types import SimpleNamespace

import blf
import bpy
import gpu
from bpy_extras.view3d_utils import location_3d_to_region_2d
from gpu_extras.batch import batch_for_shader
from gpu_extras.presets import draw_texture_2d
from mathutils import Quaternion, Vector

from . import schema, store

state = SimpleNamespace()
BLUE = (0.28, 0.73, 1.0, 1.0)
WHITE = (0.94, 0.96, 1.0, 1.0)
INK = (1.0, 0.39, 0.12, 1.0)
MUTED = (0.58, 0.66, 0.74, 1.0)


def reset():
    state.__dict__.clear()
    state.__dict__.update(
        enabled=False,
        selected=0,
        filter="all",
        page=0,
        drag=None,
        stroke=None,
        drawing=False,
        shot=None,
        preview=None,
        loop=None,
        zoom=False,
        notice="",
        left=True,
        trails=False,
        trail_index=0,
    )


reset()


def selected():
    return next((n for n in store.data()["notes"] if n["id"] == state.selected), None)


def viewport(ctx):
    area = ctx.area
    if not area or area.type != "VIEW_3D":
        area = (
            next((a for a in ctx.screen.areas if a.type == "VIEW_3D"), None) if ctx.screen else None
        )
    if not area:
        return None, None
    space = area.spaces.active
    return space, space.region_3d


def capture(ctx):
    space, r = viewport(ctx)
    if not r:
        return None
    return dict(
        pivot=list(r.view_location),
        rotation=list(r.view_rotation),
        distance=r.view_distance,
        perspective=r.view_perspective,
        lens=space.lens,
        zoom=r.view_camera_zoom,
        offset=list(r.view_camera_offset),
        camera=space.camera.name if space.camera else "",
        size=[ctx.area.width, ctx.area.height] if ctx.area else [],
    )


def restore(ctx, view):
    space, r = viewport(ctx)
    if not view or not r:
        return
    camera = view.get("camera", "")
    if view["perspective"] == "CAMERA" and (not space.camera or space.camera.name != camera):
        state.notice = "摄影机已变更，未切换工程摄影机"
        return
    r.view_perspective = view["perspective"]
    r.view_location = view["pivot"]
    r.view_rotation = Quaternion(view["rotation"])
    r.view_distance = view["distance"]
    r.view_camera_zoom = view["zoom"]
    r.view_camera_offset = view["offset"]
    space.lens = view["lens"]
    r.update()


def same_view(ctx, v):
    if not v:
        return True
    now = capture(ctx)
    if not now or v["perspective"] != now["perspective"]:
        return False
    if v["perspective"] == "CAMERA":
        return (
            v["camera"] == now["camera"]
            and abs(now["zoom"] - v["zoom"]) < 0.005
            and math.dist(now["offset"], v["offset"]) < 0.001
        )
    return (
        abs(now["lens"] - v["lens"]) < 0.01
        and abs(now["distance"] - v["distance"]) < 0.01
        and math.dist(now["pivot"], v["pivot"]) < 0.001
        and abs(Quaternion(v["rotation"]).dot(Quaternion(now["rotation"]))) > 0.99999
    )


def visible(ctx):
    return [n for n in store.data()["notes"] if matches(n, ctx)]


def matches(n, ctx):
    return (
        n
        and n["scene"] == ctx.scene.name
        and (n["status"] != "archived" if state.filter == "all" else n["status"] == state.filter)
    )


def trails(n):
    if not n or not n.get("trail"):
        return []
    return [n["trail"], *n.get("more_trails", [])]


def geometry(ctx):
    reg = ctx.region
    scale = max(1.0, ctx.preferences.system.ui_scale)
    left = 20 * scale
    right = reg.width - 20 * scale
    if ctx.preferences.system.use_region_overlap:
        for r in ctx.area.regions:
            if r.type in {"TOOLS", "UI"} and r.width > 1:
                if r.x < reg.x + reg.width / 2:
                    left += r.width
                else:
                    right -= r.width
    s = ctx.scene
    a, b = s.frame_start, s.frame_end
    if state.zoom and matches(selected(), ctx):
        n = selected()
        extra = max(8, (n["end"] - n["start"]) * 0.18)
        a, b = math.floor(n["start"] - extra), math.ceil(n["end"] + extra)
    return left, right, 25 * scale, scale, a, max(a + 1, b)


def track_x(coord, a, b, u, v):
    return u + max(0.0, min(1.0, (coord - a) / (b - a))) * (v - u)


def frame_at(ctx, x):
    left, r, _, _, a, b = geometry(ctx)
    if r <= left:
        return ctx.scene.frame_current
    return round(track_x(x, left, r, a, b))


def in_bar(ctx, x, y):
    if not state.enabled or ctx.area.type != "VIEW_3D" or ctx.region.type != "WINDOW":
        return False
    left, r, b, s, _, _ = geometry(ctx)
    return r - left > 145 * s and left <= x <= r and b <= y <= b + 52 * s


def bar_hit(ctx, x, y):
    left, r, b, s, a, z = geometry(ctx)
    for n in sorted(visible(ctx), key=lambda n: n["id"] == state.selected, reverse=True):
        if n["end"] < a or n["start"] > z:
            continue
        y0 = b + (12 + (n["id"] % 3) * 7) * s
        x1, x2 = [track_x(n[k], a, z, left, r) for k in ("start", "end")]
        if abs(y - y0) < 4 * s and x1 - 4 * s <= x <= x2 + 4 * s:
            return n
    return None


def mesh(verts, color, typ="TRIS", width=1):
    shader = gpu.shader.from_builtin(
        "POLYLINE_UNIFORM_COLOR" if typ == "LINE_STRIP" else "UNIFORM_COLOR"
    )
    if typ == "LINE_STRIP":
        verts = [(x, y, 0) for x, y in verts]
        shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        shader.uniform_float("lineWidth", width)
    shader.uniform_float("color", color)
    batch_for_shader(shader, typ, {"pos": verts}).draw(shader)


def rect(x, y, w, h, c):
    mesh([(x, y), (x + w, y), (x + w, y + h), (x, y), (x + w, y + h), (x, y + h)], c)


def label(x, y, t, c, sz):
    blf.size(0, round(sz))
    blf.position(0, x, y, 0)
    blf.color(0, *c)
    blf.draw(0, t)


def shape(stroke, w, h, s):
    pts = [(a * w, b * h) for a, b in stroke["points"]]
    if len(pts) < 2:
        return
    x, y = pts[0]
    u, v = pts[-1]
    if stroke["kind"] == "circle":
        pts = [
            (
                (x + u + (u - x) * math.cos(i * math.tau / 64)) / 2,
                (y + v + (v - y) * math.sin(i * math.tau / 64)) / 2,
            )
            for i in range(65)
        ]
    if stroke["kind"] == "arrow":
        angle = math.atan2(y - v, x - u)
        a, b = [
            (u + 15 * s * math.cos(angle + k), v + 15 * s * math.sin(angle + k))
            for k in (-0.52, 0.52)
        ]
        pts = [(x, y), (u, v), a, (u, v), b]
    mesh(pts, (0.09, 0.04, 0.01, 0.82), "LINE_STRIP", 5 * s)
    mesh(pts, INK, "LINE_STRIP", 2.6 * s)


def bar(ctx, g):
    left, r, b, s, a, z = g
    w = r - left
    frame = ctx.scene.frame_current + ctx.scene.frame_subframe

    def pos(f):
        return track_x(f, a, z, left, r)

    rect(left - 10 * s, b - 5 * s, w + 20 * s, 60 * s, (0.021, 0.03, 0.048, 0.94))
    count = max(2, round(w / (95 * s)))
    for i in range(count + 1):
        rect(left + w * i / count, b + 6 * s, 1, 24 * s, (0.5, 0.62, 0.71, 0.23))
    notes = visible(ctx)
    for n in sorted(notes, key=lambda n: n["id"] == state.selected):
        if n["end"] < a or n["start"] > z:
            continue
        col = store.COLORS[n["status"]]
        x, y = pos(n["start"]), b + (12 + (n["id"] % 3) * 7) * s
        width = pos(n["end"]) - x
        if n["id"] == state.selected:
            rect(x - 3 * s, y - 4 * s, width + 6 * s, 8 * s, WHITE)
            if width > 14 * s:
                for endpoint in (x, x + width):
                    rect(endpoint - 2 * s, y - 5 * s, 4 * s, 10 * s, WHITE)
        rect(x - 2 * s, y - 2.4 * s, width + 4 * s, 4.8 * s, col)
        rect(pos(n["focus"]) - 1.6 * s, y - 4 * s, 3.2 * s, 8 * s, col)
    if state.drag:
        start, end = sorted(state.drag)
        rect(pos(start), b + 4 * s, max(2, pos(end) - pos(start)), 28 * s, (0.08, 0.51, 1, 0.53))
        text = f"F{start:g} – F{end:g}    /    {end - start + 1:g} 帧"
    else:
        text = f"F{frame:g}    /    {len(notes)} 条批注"
    if a <= frame <= z:
        rect(pos(frame) - s, b + 3 * s, 2 * s, 29 * s, BLUE)
    label(left, b + 36 * s, text, BLUE, 12 * s)
    text_width = blf.dimensions(0, text)[0]
    if w > text_width + 435 * s:
        label(
            left + text_width + 25 * s,
            b + 36 * s,
            "点标记定位    ·    拖选区间    ·    拖端点调整    ·    Shift 新建",
            MUTED,
            11 * s,
        )
    if w > text_width + 160 * s:
        limits = f"{a}  –  {z}"
        label(r - blf.dimensions(0, limits)[0], b + 36 * s, limits, WHITE, 11 * s)


def clear_media():
    p = state.preview
    state.preview = None
    if p:
        image = preview_image(p)
        if image and image.users == 0:
            bpy.data.images.remove(image)


def preview_image(p):
    image = bpy.data.images.get(p["image"])
    if image and image.session_uid == p["uid"]:
        return image
    return next((im for im in bpy.data.images if im.session_uid == p["uid"]), None)


def clip_info(ref):
    if not ref["video"]:
        raise ValueError("请选择参考视频")
    clip = bpy.data.movieclips.load(str(store.safe_media(ref["path"])), check_existing=False)
    try:
        fps = clip.fps or 24.0
        length = clip.frame_duration
        if length <= 0:
            raise ValueError("无法读取视频时长")
        return fps, length
    finally:
        bpy.data.movieclips.remove(clip)


def open_media(ref, index=0):
    clear_media()
    path = store.safe_media(ref["path"])
    if not path.is_file():
        raise ValueError("附件文件缺失")
    img = bpy.data.images.load(str(path), check_existing=False)
    try:
        if not img.size[0]:
            raise ValueError("Blender 无法解码该附件")
        fps, duration = 24.0, img.frame_duration
        if ref["video"]:
            fps, duration = clip_info(ref)
            schema.clip_times(ref["start"], ref["end"], duration / fps)
        state.preview = dict(
            image=img.name,
            uid=img.session_uid,
            ref=ref,
            index=index,
            fps=fps,
            duration=duration,
            error="",
        )
    except Exception:
        bpy.data.images.remove(img)
        raise


def preview(ctx, g):
    left, r, b, s, _, _ = g
    p = state.preview
    if not p or p["error"]:
        return
    img = preview_image(p)
    if not img:
        state.preview = None
        return
    ref = p["ref"]
    try:
        u, v = img.size
        scale = min(
            (r - left) * (0.36 if p["index"] == -1 else 0.32) / u, ctx.region.height * 0.40 / v
        )
        w, h = u * scale, v * scale
        top = ctx.region.height - 62 * s
        x, y = (left if state.left else r - w), top - h
        rect(x - 5 * s, y - 26 * s, w + 10 * s, h + 31 * s, (0.012, 0.02, 0.03, 0.93))
        caption = ref["name"][:20]
        if ref["video"]:
            n = selected()
            scene = ctx.scene
            start = ref["start"]
            stop = ref["end"] or p["duration"] / p["fps"]
            elapsed = (
                (scene.frame_current + scene.frame_subframe - n["start"])
                * scene.render.fps_base
                / scene.render.fps
            )
            t = start + max(elapsed, 0.0) % max(0.001, stop - start)
            frame = max(1, min(p["duration"], 1 + int(t * p["fps"])))
            if img.gl_load(frame=frame):
                raise ValueError("视频解码失败")
            caption = f"REF    {t:.2f} s   ·   {start:g} – {stop:.2f} s"
        draw_texture_2d(
            gpu.texture.from_image(img), (x, y), w, h, is_scene_linear_with_rec709_srgb_target=True
        )
        label(x, y - 18 * s, caption, WHITE, 11 * s)
    except Exception as exc:
        p["error"] = str(exc)


def draw_trails(ctx, n, g):
    items = trails(n)
    if not items or not state.trails:
        return
    trail = items[state.trail_index % len(items)]
    left, _, y, s, *_ = g
    for i, (key, color, caption) in enumerate(
        [("before", INK, "修改前"), ("after", BLUE, "修改后")]
    ):
        label(left + i * 85 * s, y + 66 * s, caption, color, 12 * s)
        points = [
            location_3d_to_region_2d(ctx.region, ctx.region_data, Vector(v)) for v in trail[key]
        ]
        if any(p is None for p in points):
            continue
        mesh(points, color, "LINE_STRIP", 2.3 * s)
        for j, p in enumerate(points):
            a = (4 if abs(trail["frames"][j] - n["focus"]) < 0.001 else 1.8) * s
            rect(p.x - a, p.y - a, 2 * a, 2 * a, color)


def draw():
    ctx = bpy.context
    if not state.enabled or not ctx.region:
        return
    blend = gpu.state.blend_get()
    try:
        gpu.state.blend_set("ALPHA")
        g = geometry(ctx)
        n = selected()
        if matches(n, ctx):
            f = ctx.scene.frame_current + ctx.scene.frame_subframe
            if abs(f - n["focus"]) < 0.001 and same_view(ctx, n["view"]):
                for item in n["ink"]:
                    shape(item, ctx.region.width, ctx.region.height, g[3])
        if state.shot:
            from . import photo

            if photo.observing(ctx, n):
                return
        if g[1] - g[0] > 145 * g[3]:
            bar(ctx, g)
        if matches(n, ctx) and g[1] > g[0]:
            draw_trails(ctx, n, g)
            preview(ctx, g)
        if state.stroke:
            shape(state.stroke, ctx.region.width, ctx.region.height, g[3])
    except Exception as e:
        state.notice = str(e)
    finally:
        gpu.state.blend_set(blend)
