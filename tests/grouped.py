"""Multi-target edit, shared rig, playback-free reads and atomic rollback."""

import sys
import tempfile
from pathlib import Path

import bpy
from bpy.app.handlers import persistent

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blender_review_kit as kit
from blender_review_kit import api, motion, store

kit.register()
ctx = bpy.context
calls = []


@persistent
def changed(*_):
    calls.append(ctx.scene.frame_current)


def spec(obj, bone, axis, value):
    meta = api.inspect_target(obj, bone)
    return dict(
        object=obj,
        bone=bone,
        fingerprint=meta["fingerprint"],
        keys=[dict(channel="location", frame=8.5, axis=axis, value=value)],
    )


def send(d, targets):
    return api.request(
        dict(
            op="apply",
            project=d["project"],
            rev=d["rev"],
            id=1,
            message="同步调整",
            targets=targets,
        ),
        True,
    )


def expect_failure(d, targets):
    before = api.snapshot()
    try:
        send(d, targets)
    except (ValueError, OSError, RuntimeError) as exc:
        print("EXPECTED", exc)
    else:
        raise AssertionError("unexpected success")
    assert before == api.snapshot()


with tempfile.TemporaryDirectory() as td:
    project = Path(td) / "many.blend"
    bpy.ops.object.armature_add(enter_editmode=True)
    rig = ctx.object
    extra = rig.data.edit_bones.new("Wrist")
    extra.head = (0, 0, 1)
    extra.tail = (1, 0, 2)
    bpy.ops.object.mode_set(mode="OBJECT")
    name = rig.name
    names = api.request(dict(op="bones", object=name))
    assert len(names) == 2
    b0, b1 = rig.pose.bones
    b0.keyframe_insert(data_path="location", frame=1, index=0)
    b0.keyframe_insert(data_path="location", frame=17, index=0)
    base = rig.animation_data.action
    base.use_fake_user = True
    original_name = base.name
    ctx.scene.frame_set(4, subframe=0.5)
    bpy.ops.wm.save_as_mainfile(filepath=str(project))
    store.create("配合移动", 4, 12, 8.5)
    d = api.snapshot()
    bpy.app.handlers.frame_change_post.append(changed)
    probe = api.inspect_target(name, b0.name, frames=[1, 5, 8.5])
    assert not calls
    bpy.app.handlers.frame_change_post.remove(changed)
    targets = [spec(name, b0.name, 0, 0.5), spec(name, b1.name, 1, 0.9), spec("Cube", "", 2, 1.25)]
    expect_failure(d, targets + [targets[0]])
    expect_failure(d, targets[:-1] + [dict(targets[-1], fingerprint="stale")])
    not_legal = {**targets[2], "keys": [dict(targets[2]["keys"][0], frame=13)]}
    expect_failure(d, targets[:2] + [not_legal])
    assert not list(project.parent.glob(".*brk*blend"))
    fc = motion._curves(rig, b0)[("location", 0)]
    fc.lock = True
    expect_failure(d, [spec(name, b0.name, 0, 0.4)])
    fc.lock = False
    b0.location.x = 0.32
    expect_failure(d, [spec(name, b0.name, 0, 0.4)])
    assert abs(b0.location.x - 0.32) < 1e-6 and ctx.scene.frame_current == 4
    b0.location.x = 0
    write = api.save

    def fail():
        raise OSError("injected save failure")

    api.save = fail
    try:
        expect_failure(d, targets)
    finally:
        api.save = write
    assert rig.animation_data.action == base and base.name == original_name and base.use_fake_user
    assert ctx.scene.objects["Cube"].animation_data is None
    assert len(bpy.data.actions) == 1
    assert store.note(1)["status"] == "open"
    result = send(d, targets)
    assert result["note"]["status"] == "review"
    assert len(store.note(1)["more_trails"]) == 2
    assert store.data()["rev"] == d["rev"] + 1
    bpy.ops.wm.open_mainfile(filepath=str(project), use_scripts=False)
    assert len(bpy.data.actions) == 2
    saved = ctx.scene.objects[name].animation_data.action
    assert saved.use_fake_user and saved.name == original_name
    assert ctx.scene.frame_current == 4 and ctx.scene.frame_subframe == 0.5
    for t in targets:
        k = t["keys"][0]
        values = api.inspect_target(t["object"], t["bone"], [1, 8.5, 17])["samples"]
        assert abs(values[1]["location"][k["axis"]] - k["value"]) < 0.0001
        assert all(abs(values[i]["location"][k["axis"]]) < 0.00001 for i in (0, 2))
    print("GROUP_OK")
kit.unregister()
