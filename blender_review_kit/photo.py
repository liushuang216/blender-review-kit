"""Save the composited 3D area with its ink, only on explicit user action."""

import tempfile
import time
from pathlib import Path

import bpy
import imbuf

from . import hud, store
from .hud import state


def _finish(shot, notice=""):
    if state.shot is shot:
        state.shot = None
        state.notice = notice
        if bpy.context.screen:
            for a in bpy.context.screen.areas:
                if a.type == "VIEW_3D":
                    a.tag_redraw()


def _region(ctx):
    return next(r for r in ctx.area.regions if r.type == "WINDOW")


def _bounds(ctx):
    x, y = ctx.region.x - ctx.area.x, ctx.region.y - ctx.area.y
    left, right, _, s, *_ = hud.geometry(ctx)
    # Remove the header, tool shelf, sidebar and review controls from the image.
    low = x + int(left - 16 * s), y + int(51 * s)
    high = x + int(right + 16 * s) - 1, y + ctx.region.height - int(55 * s) - 1
    if high[0] - low[0] < max(96, 126 * s) or high[1] - low[1] < 96:
        raise ValueError("请放大视口后重试")
    return low, high


def observing(ctx, n):
    shot = state.shot
    if (
        not shot
        or ctx.area.as_pointer() != shot["area"]
        or ctx.region.as_pointer() != shot["region"]
    ):
        return False
    if (
        hud.matches(n, ctx)
        and n["id"] == shot["number"]
        and abs(ctx.scene.frame_current + ctx.scene.frame_subframe - n["focus"]) < 0.001
        and hud.same_view(ctx, n["view"])
    ):
        # The front buffer can be several swaps behind the API. Draw a small
        # per-request progress indicator below the crop, then verify its pixels
        # in the composed image. A redraw counter alone is insufficient.
        left, right, _, s, *_ = hud.geometry(ctx)
        x, y = (left + right) / 2 - 40 * s, 34 * s
        hud.rect(x - 8 * s, y - 6 * s, 96 * s, 16 * s, (0.02, 0.04, 0.06, 1.0))
        checks = []
        for i, bit in enumerate(shot["indicator"]):
            u = x + i * 4 * s
            hud.rect(
                u, y, 4 * s, 4 * s, (0.1, 0.84, 1.0, 1.0) if bit == "1" else (0.1, 0.2, 0.28, 1.0)
            )
            checks.append(
                (
                    int(y + 2 * s) + ctx.region.y - ctx.area.y,
                    int(u + 2 * s) + ctx.region.x - ctx.area.x,
                    bit == "1",
                )
            )
        shot["checks"] = checks
        shot["draws"] += 1
    return True


def _composited(buf, shot):
    with buf.with_buffer() as px:
        return all(px[y, x, 0] < 120 and (px[y, x, 2] > 185) == on for y, x, on in shot["checks"])


def _save(ctx, shot):
    n = hud.selected()
    if (
        not state.enabled
        or not hud.matches(n, ctx)
        or n["id"] != shot["number"]
        or abs(ctx.scene.frame_current + ctx.scene.frame_subframe - n["focus"]) > 0.001
        or not hud.same_view(ctx, n["view"])
        or ctx.screen.is_animation_playing
        or _bounds(ctx) != shot["bounds"]
    ):
        raise ValueError("视角或重点帧已变化，请重试")
    with tempfile.TemporaryDirectory() as tmp:
        # POST_PIXEL can contain only an overlay on Metal. Ask Blender for
        # the completed area instead. Only the crop enters project storage.
        area = Path(tmp) / "area.png"
        path = Path(tmp) / "view.png"
        if "FINISHED" not in bpy.ops.screen.screenshot_area(filepath=str(area)):
            raise ValueError("无法读取视口")
        buf = imbuf.load(str(area))
        try:
            if tuple(buf.size) != (ctx.area.width, ctx.area.height):
                raise ValueError("窗口尺寸已变更，请重试")
            if not _composited(buf, shot):
                return False
            buf.crop(*shot["bounds"])
            imbuf.write(buf, filepath=str(path))
        finally:
            buf.free()
        with store.edit(shot["rev"]) as doc:
            row = store.note(shot["number"], doc)
            row["snapshot"] = store.attachment([path])[0]["path"]
            row["snapshot_frame"] = row["focus"]
        return True


def request(ctx, n):
    if not bpy.data.filepath:
        raise ValueError("请先保存工程")
    if state.shot or state.drawing or ctx.screen.is_animation_playing:
        raise ValueError("请先暂停播放、结束绘制或等待上一张保存完成")
    region = _region(ctx)
    with ctx.temp_override(region=region):
        bounds = _bounds(ctx)
    shot = dict(
        area=ctx.area.as_pointer(),
        region=region.as_pointer(),
        file=bpy.data.filepath,
        window=ctx.window.as_pointer(),
        number=n["id"],
        rev=store.data()["rev"],
        draws=0,
        indicator="10" + format(int(store.uid()[:4], 16), "016b") + "01",
        bounds=bounds,
        deadline=time.monotonic() + 5.0,
    )
    state.shot = shot
    ctx.area.tag_redraw()

    def tick():
        if state.shot is not shot:
            return None
        ctx = bpy.context
        try:
            if (
                bpy.data.filepath != shot["file"]
                or not ctx.window
                or ctx.window.as_pointer() != shot["window"]
                or time.monotonic() > shot["deadline"]
            ):
                raise ValueError("请回到批注视口后重试")
            area = next((a for a in ctx.screen.areas if a.as_pointer() == shot["area"]), None)
            if not area or area.type != "VIEW_3D":
                raise ValueError("原视口已关闭")
            if shot["draws"] < 2:
                area.tag_redraw()
                return 0.12
            region = next(r for r in area.regions if r.as_pointer() == shot["region"])
            with ctx.temp_override(area=area, region=region):
                if not _save(ctx, shot):
                    area.tag_redraw()
                    return 0.12
            _finish(shot)
        except Exception as exc:
            _finish(shot, "保存画面失败 " + str(exc))
        return None

    bpy.app.timers.register(tick, first_interval=0.12)
