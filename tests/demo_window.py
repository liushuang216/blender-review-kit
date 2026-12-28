"""Run the documented example on an isolated copy of the demo, including an agent round trip."""

import importlib
import os
import traceback
from pathlib import Path

import bpy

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
