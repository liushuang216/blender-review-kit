"""UI + transport smoke test. Run from tools/test_window.py in a fresh Blender profile."""

import importlib
import os
import subprocess
import traceback
from pathlib import Path

import bpy

tmp = Path(os.environ["BRK_TMP"])
assert tmp.is_dir() and Path.home() == tmp
repo = Path(__file__).resolve().parents[1]
client = repo / "skills/blender-review/scripts/review.py"
kit = importlib.import_module("bl_ext.user_default.blender_review_kit")
ctx = bpy.context
testfile = tmp / ("window" + str(os.getpid()) + ".blend")
current = 0


def steps():
    area = next(a for a in ctx.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    space = area.spaces.active
    space.overlay.show_floor = True
    scene = ctx.scene
    scene.frame_end = 96
    scene.frame_set(24)
    bpy.ops.wm.save_as_mainfile(filepath=str(testfile))
    with ctx.temp_override(area=area, region=region):
        bpy.ops.brk.action(cmd="toggle")
        bpy.ops.brk.note(
            text="起跳以后，先稳住重心再向右移动。", target="Cube", start=15, focus=24, end=42
        )
        bpy.ops.brk.note(text="再多停一拍", start=52, focus=52, end=52)
        bpy.ops.brk.note(text="落地衔接", start=64, focus=74, end=83)
        kit.store.respond(2, "已延长停顿", "agent", "review")
        kit.store.respond(3, "已通过", "human", "done")
        kit.api.focus(1)
        with kit.store.edit() as d:
            n = kit.store.note(1, d)
            n["ink"] = [
                dict(kind="arrow", points=[[0.51, 0.57], [0.63, 0.65]]),
                dict(kind="circle", points=[[0.415, 0.38], [0.59, 0.60]]),
            ]
            if (tmp / "sample.mp4").exists():
                n["refs"] = kit.store.attachment([tmp / "sample.mp4"])
                n["refs"][0].update(start=0.2, end=2.25)
        if n["refs"]:
            bpy.ops.brk.action(cmd="preview", number=0)
        bpy.ops.brk.action(cmd="write")
    yield 1.3
    with ctx.temp_override(area=area, region=region):
        print("CHECK_UI", kit.ui.S.notice, kit.ui.S.preview, flush=True)
        print(
            "REGIONS",
            [
                (r.type, r.width, r.active_panel_category if r.type == "UI" else "")
                for r in area.regions
            ],
        )
        bpy.ops.screen.screenshot_area(filepath=str(tmp / "preview.png"))
        assert not kit.ui.S.notice, kit.ui.S.notice
        assert not kit.ui.S.preview or not kit.ui.S.preview["error"]
        scene.frame_set(41)
    yield 0.7
    with ctx.temp_override(area=area, region=region):
        bpy.ops.screen.screenshot_area(filepath=str(tmp / "compare.png"))
        kit.api.focus(1)

    def event(kind, value, x, y):
        ctx.window.event_simulate(type=kind, value=value, x=region.x + int(x), y=region.y + int(y))

    with ctx.temp_override(area=area, region=region):
        left, r, b, scale, *_ = kit.ui.hud.geometry(ctx)
        y = b + 38 * scale
        x = left + (r - left) * 0.26
        end = left + (r - left) * 0.65
    event("MOUSEMOVE", "NOTHING", x, y)
    event("LEFTMOUSE", "PRESS", x, y)
    yield 0.20
    event("MOUSEMOVE", "NOTHING", end, y)
    yield 0.18
    assert kit.ui.S.drag and kit.ui.S.drag[0] < kit.ui.S.drag[1]
    print("TEST_DRAG", kit.ui.S.drag, flush=True)
    event("LEFTMOUSE", "RELEASE", end, y)
    yield 0.5
    with ctx.temp_override(area=area, region=region):
        bpy.ops.screen.screenshot_area(filepath=str(tmp / "create.png"))
    event("ESC", "PRESS", end, y)
    event("ESC", "RELEASE", end, y)
    yield 0.2
    with ctx.temp_override(area=area, region=region):
        bpy.ops.brk.draw("INVOKE_DEFAULT", kind="pen")
    x = region.width * 0.25
    y = region.height * 0.45
    event("LEFTMOUSE", "PRESS", x, y)
    event("MOUSEMOVE", "NOTHING", x + 22, y + 23)
    event("LEFTMOUSE", "RELEASE", x + 48, y + 25)
    yield 0.3
    event("ESC", "PRESS", x, y)
    event("ESC", "RELEASE", x, y)
    yield 0.3
    assert len(kit.store.note(1)["ink"]) == 3
    print("TEST_INK", len(kit.store.note(1)["ink"]), flush=True)
    py = os.environ["BRK_PYTHON"]
    agent = subprocess.Popen(
        [py, str(repo / "tests/client.py"), str(client), kit.bridge.active["session"]]
    )
    while agent.poll() is None:
        yield 0.35
    assert agent.returncode == 0
    assert kit.store.note(1)["status"] == "review"
    scene.frame_set(24)
    assert abs(ctx.scene.objects["Cube"].location.x - 0.8) < 1e-5
    with ctx.temp_override(area=area, region=region):
        bpy.ops.brk.action(cmd="trails")
    yield 0.4
    with ctx.temp_override(area=area, region=region):
        bpy.ops.screen.screenshot_area(filepath=str(tmp / "trail.png"))
    assert not kit.ui.S.notice, kit.ui.S.notice
    print("WINDOW_OK", testfile, flush=True)
    (tmp / "project").write_text(str(testfile))
    kit.bridge.stop()
    with ctx.temp_override(area=area, region=region):
        bpy.ops.brk.action(cmd="toggle")
    yield 0.25


tasks = steps()


def tick():
    try:
        return next(tasks)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(tick, first_interval=1)
