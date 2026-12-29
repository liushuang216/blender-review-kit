"""Short-lived, user-only filesystem mailbox. No socket and no executable payloads."""

import json
import os
import time
from pathlib import Path

import bpy

from . import api, schema, store

active = None
warning = ""


def _base():
    return Path.home() / ".blender-review-kit" / "sessions"


def start(write=False):
    global active, warning
    if not bpy.data.filepath:
        raise ValueError("请先保存工程")
    store.data()
    store.check_current()
    stop()
    sid = store.uid()
    root = _base() / sid
    root.mkdir(mode=0o700, parents=True)
    info = dict(
        session=sid,
        blend=bpy.data.filepath,
        pid=os.getpid(),
        write=write,
        expires=time.time() + 3600,
        heartbeat=time.time(),
    )
    warning = ""
    store.atomic(root / "session.json", info)
    active = info
    return sid


def handoff(number):
    """A pasteable task for any local agent that knows the blender-review Skill."""
    if not active or active["expires"] <= time.time() or active["blend"] != bpy.data.filepath:
        raise ValueError("请先建立本机连接")
    store.check_current()
    n = store.note(number)
    d = store.data()
    task = (
        "按这条意见修改当前工程，检查前后衔接后提交给我复核。保留其他批注和已确认的修改。"
        if active["write"] and n["status"] == "open"
        else "只分析这条意见和当前画面，给我修改建议，先不要写入。"
    )
    return (
        f"请使用 blender-review Skill 连接本机 Blender 会话 {active['session']}。"
        f"核对工程 ID {d['project']} 和修订 {d['rev']}，只处理批注 #{number}。"
        "先读取批注全文、回复和相关参考资料，版本不符时先核对。" + task
    )


def stop():
    global active, warning
    if active:
        root = _base() / active["session"]
        active = None
        try:
            (root / "session.json").unlink(missing_ok=True)
        except OSError as exc:
            warning = str(exc)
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
                if (
                    not isinstance(payload, dict)
                    or not schema.finite(payload.get("expires"))
                    or payload["expires"] < time.time()
                ):
                    raise ValueError("请求超时，未执行")
                result = api.request(payload, active["write"])
                response = {"ok": True, "result": result, "rev": store.data()["rev"]}
                if store._warning:
                    response["warning"] = store._warning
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
