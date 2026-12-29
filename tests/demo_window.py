"""Run the documented example on an isolated copy of the demo, including an agent round trip."""

import importlib
import os
import traceback
from pathlib import Path

import bpy
import imbuf

tmp = Path(os.environ["BRK_TMP"])
assert tmp == Path.home() and Path(bpy.data.filepath).parent == tmp
kit = importlib.import_module("bl_ext.user_default.blender_review_kit")
ctx = bpy.context


def steps():
    area = next(a for a in ctx.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    with ctx.temp_override(area=area, region=region):
        bpy.ops.brk.action(cmd="toggle")
        kit.api.focus(1)
    yield 1.1
    with ctx.temp_override(area=area, region=region):
        print("DEMO_VIEW", area.spaces.active.region_3d.view_location)
        bpy.ops.screen.screenshot_area(filepath=str(tmp / "demo.png"))
        bpy.ops.brk.action(cmd="snapshot")
    for _ in range(50):
        yield 0.12
        if not kit.ui.S.shot:
            break
    with ctx.temp_override(area=area, region=region):
        assert "snapshot" in kit.store.note(1), kit.ui.S.notice
        before = kit.api.inspect_target("Pip", frames=[22, 34, 46])
        snap = kit.api.snapshot()
        kit.api.request(
            dict(
                op="apply",
                id=1,
                project=snap["project"],
                rev=snap["rev"],
                object="Pip",
                message="最高点已抬高 0.7，F22 起跳和 F46 落点保持不变。",
                fingerprint=before["fingerprint"],
                keys=[dict(channel="location", frame=34, axis=2, value=2.6)],
            ),
            True,
        )
        after = kit.api.inspect_target("Pip", frames=[22, 34, 46])
        for i in (0, 2):
            assert before["samples"][i] == after["samples"][i]
        assert abs(after["samples"][1]["location"][2] - 2.6) < 1e-5
        bpy.ops.brk.action(cmd="trails")
    yield 0.55
    with ctx.temp_override(area=area, region=region):
        bpy.ops.screen.screenshot_area(filepath=str(tmp / "reviewed.png"))
        assert not kit.ui.S.notice, kit.ui.S.notice
    yield 0.2
    with ctx.temp_override(area=area, region=region):
        bpy.ops.brk.action(cmd="preview", number=-1)
    # GPU readback can lag the draw that enabled the inset. Wait for visible
    # evidence of the original character instead of assuming a fixed frame time.
    for attempt in range(25):
        area.tag_redraw()
        yield 0.16
        with ctx.temp_override(area=area, region=region):
            assert kit.ui.S.preview and not kit.ui.S.preview["error"]
            assert not kit.ui.S.notice, kit.ui.S.notice
            path = tmp / "original.png"
            bpy.ops.screen.screenshot_area(filepath=str(path))
            left, right, _, scale, *_ = kit.ui.hud.geometry(ctx)
            buf = imbuf.load(str(path))
            try:
                with buf.with_buffer() as px:
                    samples = sum(
                        px[y, x, 0] > 165 and px[y, x, 2] < 85
                        for y in range(int(area.height * 0.57), int(area.height - 65 * scale), 5)
                        for x in range(int(left), int(left + (right - left) * 0.34), 5)
                    )
            finally:
                buf.free()
        if samples > 12:
            print("REFERENCE_PIXELS", samples, "attempt", attempt + 1)
            break
        ctx.scene.frame_set(34)
    else:
        raise AssertionError("The original character is missing from the reference inset")
    print("DEMO_OK", flush=True)


it = steps()


def tick():
    try:
        return next(it)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick, first_interval=1)
