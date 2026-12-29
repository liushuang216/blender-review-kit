"""UI + transport smoke test. Run from tools/test_window.py in a fresh Blender profile."""

import importlib
import os
import shutil
import subprocess
import traceback
import zipfile
from pathlib import Path

import bpy
import imbuf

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
    ctx.workspace.name = "Director workspace"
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
            fps, length = kit.ui.hud.clip_info(n["refs"][0])
            assert abs(length / fps - 3) < 0.01
            bpy.ops.brk.trim(index=0, start=0.2, end=2.25)
            bpy.ops.brk.action(cmd="preview", number=0)
        bpy.ops.brk.action(cmd="read")
        assert "先不要写入" in kit.bridge.handoff(1)
        bpy.ops.brk.action(cmd="write")
        assert "提交给我复核" in kit.bridge.handoff(1)
        assert kit.bridge.active["session"] in kit.bridge.handoff(1)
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
        bpy.ops.brk.action(cmd="snapshot")
    for _ in range(50):
        yield 0.12
        if not kit.ui.S.shot:
            break
    assert not kit.ui.S.notice, kit.ui.S.notice
    assert not kit.ui.S.shot
    with ctx.temp_override(area=area, region=region):
        saved = kit.store.note(1)["snapshot"]
        still = kit.store.safe_media(saved)
        shutil.copyfile(still, tmp / "still.png")
        assert still.read_bytes().startswith(b"\x89PNG")
        # A POST_PIXEL-only capture on Metal misses the central shaded cube.
        buf = imbuf.load(str(still))
        try:
            start, _ = kit.ui.photo._bounds(ctx)
            x, y = area.width // 2 - start[0], area.height // 2 - start[1]
            with buf.with_buffer() as px:
                assert max(px[y, x, j] for j in range(3)) > 60
                # Synthetic video has saturated colour bars which are absent from this area.
                w, h = buf.size
                assert (
                    sum(
                        px[v, u, 1] > 210 and px[v, u, 0] < 40
                        for u in range(w // 12, w // 4, 6)
                        for v in range(h * 3 // 4, h * 7 // 8, 6)
                    )
                    < 10
                )
        finally:
            buf.free()
        bpy.ops.brk.action(cmd="preview", number=-1)
        assert kit.ui.S.preview["index"] == -1
        assert not kit.ui.S.preview["error"]
        packed = kit.api.export_bundle()
        with zipfile.ZipFile(packed) as z:
            assert z.read(testfile.name + ".review/" + saved) == still.read_bytes()
            assert sum(s.endswith(".png") for s in z.namelist()) == 1
        print("PHOTO_OK", still.stat().st_size, flush=True)
    for _ in range(4):
        area.tag_redraw()
        yield 0.16
    with ctx.temp_override(area=area, region=region):
        bpy.ops.screen.screenshot_area(filepath=str(tmp / "review-image.png"))
        bpy.ops.brk.action(cmd="preview", number=-1)
        if n["refs"]:
            bpy.ops.brk.action(cmd="preview", number=0)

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
    # The handle of the selected note opens the existing editor rather than a new note.
    with ctx.temp_override(area=area, region=region):
        origin = kit.ui.hud.track_x(42, 1, 96, left, r)
        yy = b + 19 * scale
        to = kit.ui.hud.track_x(48, 1, 96, left, r)
    event("MOUSEMOVE", "NOTHING", origin, yy)
    event("LEFTMOUSE", "PRESS", origin, yy)
    yield 0.2
    event("MOUSEMOVE", "NOTHING", to, yy)
    yield 0.2
    assert kit.ui.S.drag == (15, 48), kit.ui.S.drag
    event("LEFTMOUSE", "RELEASE", to, yy)
    yield 0.25
    event("ESC", "PRESS", to, yy)
    event("ESC", "RELEASE", to, yy)
    yield 0.25
    assert kit.store.note(1)["end"] == 42
    scene.frame_end = 8200
    scene.frame_start = 5000
    scene.frame_set(6000)
    event("MOUSEMOVE", "NOTHING", x, y)
    event("LEFTMOUSE", "PRESS", x, y)
    yield 0.2
    event("MOUSEMOVE", "NOTHING", end, y)
    yield 0.3
    assert kit.ui.S.drag and kit.ui.S.drag[0] > 5000 and kit.ui.S.drag[1] > 7000, kit.ui.S.drag
    for attempt in range(20):
        area.tag_redraw()
        yield 0.15
        with ctx.temp_override(area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=str(tmp / "long.png"))
            buf = imbuf.load(str(tmp / "long.png"))
            try:
                with buf.with_buffer() as px:
                    mid = int(b + 18 * scale) + region.y - area.y
                    coord = int((x + end) / 2) + region.x - area.x
                    if px[mid, coord, 2] > px[mid, coord, 0] + 50:
                        break
            finally:
                buf.free()
    else:
        raise AssertionError("Missing long timeline highlight")
    print("LONG_OK", kit.ui.S.drag, flush=True)
    event("ESC", "PRESS", end, y)
    event("ESC", "RELEASE", end, y)
    event("LEFTMOUSE", "RELEASE", end, y)
    yield 0.3
    scene.frame_start = 1
    scene.frame_end = 96
    with ctx.temp_override(area=area, region=region):
        assert kit.ui.S.drag is None
        bpy.ops.brk.action(cmd="pick", number=2)
        bpy.ops.brk.action(cmd="status", value="archived")
        assert len(kit.api.request({"op": "summary"})["notes"]) == 2
        assert kit.ui.S.selected == 0
        bpy.ops.brk.action(cmd="filter", value="archived")
        bpy.ops.brk.action(cmd="step", number=1)
        assert kit.ui.S.selected == 2
        bpy.ops.brk.action(cmd="restore")
        assert kit.store.note(2)["status"] == "review"
        bpy.ops.brk.action(cmd="step", number=-1)
        assert kit.ui.S.selected == 1
        print("ARCHIVE_OK", flush=True)
        kit.ui.set_range(scene, True, 68, 90)
        bpy.ops.brk.action(cmd="loop")
        assert (scene.frame_preview_start, scene.frame_preview_end) == (15, 42)
        kit.api.save()
        assert (scene.frame_preview_start, scene.frame_preview_end) == (15, 42)
        bpy.ops.brk.action(cmd="loop")
        assert scene.use_preview_range and (scene.frame_preview_start, scene.frame_preview_end) == (
            68,
            90,
        )
        scene.use_preview_range = False
        print("LOOP_OK", flush=True)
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
        # Reopen with only a journal update. The next writer must see this reply.
        bpy.ops.brk.reply(number=1, text="向右幅度收小一点", reopen=True)
        assert kit.store.note(1)["status"] == "open"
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
