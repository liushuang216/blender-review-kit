"""Short-lived, user-only filesystem mailbox. No socket and no executable payloads."""

import json
import os
import time
from pathlib import Path

import bpy

from . import api, store

active = None
warning = ""


def _base():
    return Path.home() / ".blender-review-kit" / "sessions"


def start(write=False):
    global active, warning
    if not bpy.data.filepath:
        raise ValueError("请先保存工程")
    store.data()
    stop()
    sid = store.uid()
    root = _base() / sid
    root.mkdir(mode=0o700, parents=True)
    active = dict(
        session=sid,
        blend=bpy.data.filepath,
        pid=os.getpid(),
        write=write,
        expires=time.time() + 3600,
        heartbeat=time.time(),
    )
    warning = ""
    store.atomic(root / "session.json", active)
    return sid


def stop():
    global active
    if active:
        root = _base() / active["session"]
        active = None
        (root / "session.json").unlink(missing_ok=True)
        try:
            root.rmdir()
        except OSError:
            pass


def poll():
    global warning
    if not active:
        return 1.0
    try:
        if bpy.data.filepath != active["blend"] or time.time() > active["expires"]:
            stop()
            return 1.0
        root = _base() / active["session"]
        if time.time() - active["heartbeat"] >= 3:
            active["heartbeat"] = time.time()
            store.atomic(root / "session.json", active)
        for path in sorted(root.glob("*.request")):
            try:
                if path.is_symlink() or path.stat().st_size > 512000:
                    raise ValueError("请求文件无效")
                payload = json.loads(path.read_text("utf8"))
                if payload.get("expires", 0) < time.time():
                    raise ValueError("请求超时，未执行")
                result = api.request(payload, active["write"])
                response = {"ok": True, "result": result, "rev": store.data()["rev"]}
            except Exception as exc:
                response = {"ok": False, "error": str(exc)}
            path.unlink(missing_ok=True)
            store.atomic(path.with_suffix(".response"), response)
            if bpy.context.screen:
                for a in bpy.context.screen.areas:
                    if a.type == "VIEW_3D":
                        a.tag_redraw()
            break
    except Exception as exc:
        warning = str(exc)
        stop()
    return 0.25
