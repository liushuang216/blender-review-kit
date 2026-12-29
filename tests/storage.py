"""Storage lifecycle, including Save As without ever opening the panel."""

import json
import sys
import tempfile
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blender_review_kit as kit
from blender_review_kit import api, store

kit.register()
with tempfile.TemporaryDirectory() as temp:
    td = Path(temp)
    first = td / "original.blend"
    second = td / "branch.blend"
    store.create("第一条", 1, 3, 2)
    bpy.ops.wm.save_as_mainfile(filepath=str(first))
    assert (store.folder() / "review.json").is_file()
    f = td / "image.png"
    im = bpy.data.images.new("ref", width=6, height=6)
    im.filepath_raw = str(f)
    im.file_format = "PNG"
    im.save()
    with store.edit() as d:
        d["notes"][0]["refs"] = store.attachment([f, f])
    assert len(list((store.folder() / "media").glob("*.png"))) == 1
    api.save()
    store.respond(1, "重开后直接另存", "human")
    before = store.data().copy()
    bpy.ops.wm.open_mainfile(filepath=str(first), use_scripts=False)
    assert store._cache is None
    bpy.ops.wm.save_as_mainfile(filepath=str(second))
    assert json.loads(bpy.data.texts[store.TEXT].as_string()) == before
    assert json.loads((store.folder() / "review.json").read_text()) == before
    assert store.safe_media(store.note(1)["refs"][0]["path"]).is_file()
    api.save()
    assert store.data() == before
    # A second process replaced the .blend without touching its journal.
    second.write_bytes(first.read_bytes())
    # A Save Copy operation must not make an external replacement look current.
    bpy.ops.wm.save_as_mainfile(filepath=str(td / "copy.blend"), copy=True)
    for action in (lambda: store.respond(1, "过期"), api.checkpoint, api.export_bundle):
        try:
            action()
        except ValueError as e:
            assert ".blend" in str(e)
        else:
            raise AssertionError("external edit ignored")
    print("STORAGE_OK")
kit.unregister()
