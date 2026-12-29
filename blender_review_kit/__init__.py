"""Blender Review Kit. No project changes or agent connections on activation."""

import bpy
from bpy.app.handlers import persistent

from . import api, bridge, store, ui

__all__ = ["api", "register", "unregister"]


@persistent
def reset(_dummy):
    bridge.stop()
    store.reset()
    ui.reset()


@persistent
def pre(_dummy):
    ui.loop_range(False)
    try:
        store.before_save()
    except Exception as exc:
        bridge.warning = str(exc)
        print("Blender Review Kit:", exc)


@persistent
def resume_loop(_dummy):
    ui.loop_range(True)


@persistent
def post(filepath):
    try:
        store.after_save(filepath)
    except Exception as exc:
        bridge.warning = str(exc)
        print("Blender Review Kit:", exc)
    finally:
        resume_loop(filepath)


hooks = (
    (bpy.app.handlers.load_post, reset),
    (bpy.app.handlers.save_pre, pre),
    (bpy.app.handlers.save_post, post),
    (bpy.app.handlers.save_post_fail, resume_loop),
)


def register():
    for h, fn in hooks:
        h.append(fn)
    ui.register()
    if not bpy.app.background:
        bpy.app.timers.register(bridge.poll, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(bridge.poll):
        bpy.app.timers.unregister(bridge.poll)
    for h, fn in hooks:
        if fn in h:
            h.remove(fn)
    ui.unregister()
    reset(None)
