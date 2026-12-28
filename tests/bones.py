"""Pose, fractional time, conflict, restore and locked-channel coverage."""

import json
import sys
import tempfile
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blender_review_kit as kit
from blender_review_kit import api, store

kit.register()
with tempfile.TemporaryDirectory() as d:
    project = Path(d) / "pose.blend"
    ctx = bpy.context
    bpy.ops.object.armature_add()
    rig = ctx.object
    obj = rig.name
    bone = rig.pose.bones[0]
    which = bone.name
    bone.rotation_mode = "XYZ"
    bpy.ops.wm.save_as_mainfile(filepath=str(project))
    number = store.create("测试骨骼", 4.25, 4.25, 4.25, target=obj, bone=which)

    def change(v):
        snapshot = api.inspect_target(obj, which)
        return api.apply_patch(
            number,
            store.data()["rev"],
            "调整角度",
            obj,
            which,
            snapshot["fingerprint"],
            [dict(frame=4.25, channel="rotation_euler", axis=1, value=v)],
        )

    bone.lock_rotation[1] = True
    try:
        change(0.25)
        raise AssertionError("lock ignored")
    except ValueError as e:
        print("EXPECTED", e)
    bone.lock_rotation[1] = False
    for angle in (0.2, 0.35, 0.4):
        change(angle)
        samples = api.inspect_target(obj, which, [1, 4.25, 10])["samples"]
        assert abs(samples[1]["rotation_euler"][1] - angle) < 1e-5
        assert all(abs(samples[i]["rotation_euler"][1]) < 1e-5 for i in (0, 2))
        store.respond(number, "继续调整", "human", "open")
    assert len(list(project.parent.glob(".*.brk-*.blend"))) == 2
    checkpoint = kit.api.save

    def fail_save():
        raise OSError("test save failure")

    kit.api.save = fail_save
    state = api.snapshot()
    try:
        change(0.6)
        raise AssertionError("simulated failure ignored")
    except OSError:
        pass
    finally:
        kit.api.save = checkpoint
    assert state == api.snapshot()
    assert (
        abs(api.inspect_target(obj, which, [4.25])["samples"][0]["rotation_euler"][1] - 0.4) < 1e-5
    )
    journal = store.folder() / "review.json"
    changed = api.snapshot()
    changed["rev"] += 1
    journal.write_text(json.dumps(changed))
    try:
        change(0.75)
        raise AssertionError("conflict ignored")
    except ValueError as e:
        print("EXPECTED", e)
    assert (
        abs(api.inspect_target(obj, which, [4.25])["samples"][0]["rotation_euler"][1] - 0.4) < 1e-5
    )
    assert json.loads(journal.read_text()) == changed
    print("BONE_OK")
kit.unregister()
