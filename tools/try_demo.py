"""Load the local review extension only for this Blender session."""

import importlib
import sys
from pathlib import Path

import bpy

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
kit = importlib.import_module("blender_review_kit")
kit.register()


def show():
    ctx = bpy.context
    area = next((a for a in ctx.screen.areas if a.type == "VIEW_3D"), None)
    if area:
        window = next(r for r in area.regions if r.type == "WINDOW")
        with ctx.temp_override(area=area, region=window):
            bpy.ops.brk.action(cmd="toggle")
            notes = [
                n
                for n in kit.api.list_notes()
                if n["scene"] == ctx.scene.name and n["status"] != "archived"
            ]
            if notes:
                kit.api.focus(notes[0]["id"])
    return None


bpy.app.timers.register(show, first_interval=0.5)


def check_demo():
    assert kit.ui.S.enabled and kit.ui.S.selected == 1
    assert len(kit.api.list_notes()) == 3
    print("LAUNCHER_OK", flush=True)
    bpy.ops.wm.quit_blender()


if "--" in sys.argv and sys.argv[-1] == "--check-demo":
    bpy.app.timers.register(check_demo, first_interval=1.4)
