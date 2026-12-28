"""Run in a fresh Blender process. Use only synthetic, disposable data."""

import json
import sys
import tempfile
import zipfile
from pathlib import Path

import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import blender_review_kit as kit  # noqa: E402
from blender_review_kit import api, store  # noqa: E402

kit.register()
ctx = bpy.context
with tempfile.TemporaryDirectory() as td:
    project = Path(td) / "test.blend"
    scene = ctx.scene
    target = ctx.object
    bpy.ops.wm.save_as_mainfile(filepath=str(project))
    scene.frame_set(8, subframe=0.25)
    target.keyframe_insert(data_path="location", frame=1, index=0)
    target.keyframe_insert(data_path="location", frame=20, index=0)
    idx = store.create("落地位置偏左，请改走位", 3, 15, 8.25, target=target.name)
    idx2 = store.create("机位暂时保留", 8.25, 8.25, 8.25)
    assert idx2 != idx
    store.respond(idx2, "收到", "human", "done")
    img = bpy.data.images.new("sample", width=16, height=16)
    img.filepath_raw = str(Path(td) / "test.png")
    img.file_format = "PNG"
    img.save()
    with store.edit() as d:
        note = store.note(idx, d)
        note["refs"] = store.attachment([img.filepath_raw])
        note["ink"] = [dict(kind="arrow", points=[[0.4, 0.5], [0.5, 0.6]])]
    snap = api.snapshot()
    assert len(api.list_notes("open")) == 1
    inspect = api.inspect_target("Cube", "", [1, 8, 20])
    patch = dict(
        op="apply",
        id=idx,
        project=snap["project"],
        rev=snap["rev"],
        message="调整落地",
        object="Cube",
        fingerprint=inspect["fingerprint"],
        keys=[dict(frame=8, channel="location", axis=0, value=2.5)],
    )

    def reject(data, write=True):
        try:
            api.request(data, write)
        except ValueError as e:
            print("EXPECTED", e)
        else:
            raise AssertionError(data)

    reject(patch, False)
    reject({**patch, "fingerprint": "stale"})
    reject({**patch, "keys": [{**patch["keys"][0], "frame": 19}]})
    reject({**patch, "keys": [{**patch["keys"][0], "channel": "name"}]})
    reject({**patch, "op": "execute"})
    reject({**patch, "op": "submit", "id": idx2})
    result = api.request(patch, True)
    assert Path(result["backup"]).exists()
    reject(patch)
    assert Path(bpy.data.filepath) == project
    bpy.ops.wm.open_mainfile(filepath=str(project), load_ui=False, use_scripts=False)
    embedded = json.loads(bpy.data.texts[store.TEXT].as_string())
    assert embedded == store.data()
    assert store.note(1)["status"] == "review" and store.note(1)["focus"] == 8.25
    assert store.safe_media(store.note(1)["refs"][0]["path"]).exists()
    for f, x in [(1, 0.0), (8, 2.5), (20, 0.0)]:
        ctx.scene.frame_set(f)
        assert abs(ctx.scene.objects["Cube"].location.x - x) < 1e-6
    store.respond(1, "再向左一些", "human", "open")
    bpy.ops.wm.open_mainfile(filepath=str(project), load_ui=False, use_scripts=False)
    assert store.note(1)["status"] == "open"
    store.respond(1, "通过", "human", "done")
    api.save()
    assert len(store.note(1)["replies"]) == 3
    archive = api.export_bundle()
    assert Path(bpy.data.filepath) == project
    with zipfile.ZipFile(archive) as z:
        assert sorted(z.namelist()) == sorted(
            [
                "test.blend",
                "test.blend.review/review.json",
                "test.blend.review/" + store.note(1)["refs"][0]["path"],
            ]
        )
        z.extractall(Path(td) / "handoff")
    bpy.ops.wm.open_mainfile(
        filepath=str(Path(td) / "handoff" / project.name), load_ui=False, use_scripts=False
    )
    assert store.note(1)["status"] == "done"
    assert store.safe_media(store.note(1)["refs"][0]["path"]).exists()
    print("ROUNDTRIP_OK", store.data()["rev"])
kit.unregister()
