"""Public Python API shared by the UI, structured local requests and MCP."""

import copy
import time
from pathlib import Path

import bpy

from . import motion, schema, store
from .motion import inspect_target as inspect_target


def snapshot():
    return {
        **copy.deepcopy(store.data()),
        "blend": bpy.data.filepath,
        "scene": bpy.context.scene.name,
        "media_root": str(store.folder()) if bpy.data.filepath else None,
    }


def list_notes(status=None):
    return [n for n in snapshot()["notes"] if not status or n["status"] == status]


def get_note(number):
    return copy.deepcopy(store.note(number))


def focus(number):
    from . import ui

    ui.select(bpy.context, number, True)
    return get_note(number)


def submit(number, message, rev):
    store.respond(number, message, "agent", "review", rev)
    return get_note(number)


def checkpoint():
    if not bpy.data.filepath:
        raise ValueError("请先保存工程")
    store.data()
    store.check_current()
    file = Path(bpy.data.filepath)
    # Keep backups beside the project so // paths still resolve when recovered.
    prefix = "." + file.name + ".brk-"
    destination = file.with_name(prefix + str(time.time_ns()) + ".blend")
    result = bpy.ops.wm.save_as_mainfile(
        filepath=str(destination), copy=True, check_existing=False, relative_remap=False
    )
    if "FINISHED" not in result or not destination.is_file():
        raise ValueError("未能创建恢复点")
    return destination


def prune(latest):
    prefix = latest.name.rsplit("-", 1)[0] + "-"
    try:
        siblings = list(latest.parent.iterdir())
    except OSError:
        return
    backups = sorted(
        p
        for p in siblings
        if p.name.startswith(prefix)
        and p.suffix == ".blend"
        and len(p.stem[len(prefix) :]) == 19
        and p.stem[len(prefix) :].isdigit()
        and p.is_file()
        and not p.is_symlink()
    )
    for path in backups[:-2]:
        try:
            path.unlink()
        except OSError:
            pass


def save():
    store.data()
    store.check_current()
    if not bpy.data.filepath or "FINISHED" not in bpy.ops.wm.save_as_mainfile(
        filepath=bpy.data.filepath, check_existing=False, relative_remap=False
    ):
        raise ValueError("工程保存失败，请检查文件权限和剩余空间")


def apply_patch(number, rev, message, obj, bone, fingerprint, keys):
    return apply_many(
        number, rev, message, [dict(object=obj, bone=bone, fingerprint=fingerprint, keys=keys)]
    )


def apply_many(number, rev, message, changes):
    d = store.data()
    n = store.note(number)
    if (
        type(rev) is not int
        or rev != d["rev"]
        or n["status"] != "open"
        or n["scene"] != bpy.context.scene.name
    ):
        raise ValueError("批注或场景已变化，请重新读取")
    if bpy.context.screen and bpy.context.screen.is_animation_playing:
        raise ValueError("请暂停播放后再提交修改")
    message = store.message(message)
    edits = motion.prepare(n, changes)
    backup = checkpoint()
    with motion.stage(edits, n) as trails:
        with store.edit(rev, persist=save) as updated:
            row = store.note(number, updated)
            row["status"] = "review"
            row["trail"] = trails[0]
            row["more_trails"] = trails[1:]
            row["replies"].append(
                dict(
                    author="agent",
                    text=message,
                    at=int(time.time()),
                    status="review",
                    guards=[{**e.where(), **k} for e in edits for k in e.guards],
                )
            )
    prune(backup)
    return {"saved": bpy.data.filepath, "backup": str(backup), "note": get_note(number)}


def request(payload, write=False):
    """Allowlist for both transports. Calls never accept filenames or Python source."""
    if not isinstance(payload, dict) or not isinstance(payload.get("op"), str):
        raise ValueError("请求需要指定操作")
    op = payload["op"]
    d = store.data()
    if op == "list":
        return snapshot()
    if op == "summary":
        return {
            "blend": bpy.data.filepath,
            "scene": bpy.context.scene.name,
            "project": d["project"],
            "media_root": str(store.folder()) if bpy.data.filepath else None,
            "rev": d["rev"],
            "notes": [
                {
                    k: n.get(k, "")
                    for k in (
                        "id",
                        "status",
                        "scene",
                        "start",
                        "end",
                        "focus",
                        "target",
                        "bone",
                        "text",
                    )
                }
                for n in d["notes"]
                if n["status"] != "archived"
            ],
        }
    if op == "get":
        return get_note(payload["id"])
    if op == "bones":
        obj = bpy.context.scene.objects.get(payload["object"])
        if not obj or not obj.pose:
            raise ValueError("没有找到骨架对象")
        return [b.name for b in obj.pose.bones]
    if op == "objects":
        return [{"name": o.name, "type": o.type} for o in bpy.context.scene.objects]
    if op == "inspect":
        return inspect_target(payload["object"], payload.get("bone", ""), payload.get("frames", []))
    if not write:
        raise ValueError("此会话只读")
    from .hud import state

    if (
        state.drawing
        or state.drag
        or state.shot
        or (bpy.context.screen and bpy.context.screen.is_animation_playing)
    ):
        raise ValueError("请先结束绘制、拖选或播放，等待画面保存完毕")
    store.check_current()
    if (
        type(payload.get("rev")) is not int
        or payload.get("project") != d["project"]
        or payload.get("rev") != d["rev"]
    ):
        raise ValueError("工程或版本不匹配，请重新读取")
    if op == "focus":
        return focus(payload["id"])
    if op == "apply" and "targets" in payload:
        if {"keys", "object", "fingerprint", "bone"}.intersection(payload):
            raise ValueError("多目标格式不能与单目标格式混用")
        return apply_many(payload["id"], payload["rev"], payload["message"], payload["targets"])
    if op == "apply":
        return apply_patch(
            payload["id"],
            payload["rev"],
            payload["message"],
            payload["object"],
            payload.get("bone", ""),
            payload["fingerprint"],
            payload["keys"],
        )
    if op in {"reply", "submit"}:
        n = store.note(payload["id"])
        if n["status"] in ("done", "archived"):
            raise ValueError("批注已关闭")
        store.message(payload["message"])
        backup = checkpoint()
        store.respond(
            n["id"],
            payload["message"],
            "agent",
            "review" if op == "submit" else "",
            payload["rev"],
            persist=save,
        )
        prune(backup)
        return get_note(n["id"])
    raise ValueError("未知操作")


def export_bundle():
    """A review hand-off, excluding backups, unused media, project dependencies and live state."""
    import tempfile
    import zipfile

    doc = store.data()
    if not bpy.data.filepath or not doc["rev"]:
        raise ValueError("请先保存工程并添加批注")
    file = Path(bpy.data.filepath)
    store.check_current()
    attachments = set(schema.resources(doc))
    for path in attachments:
        if not store.safe_media(path).is_file():
            raise ValueError("参考文件缺失，未打包 " + path)
    archive = file.with_name(
        file.stem + "-review-" + time.strftime("%Y%m%d-%H%M%S") + "-" + store.uid()[:5] + ".zip"
    )
    with tempfile.TemporaryDirectory(dir=file.parent) as temp:
        copyfile = Path(temp) / file.name
        result = bpy.ops.wm.save_as_mainfile(
            filepath=str(copyfile), copy=True, check_existing=False, relative_remap=False
        )
        if "FINISHED" not in result:
            raise ValueError("无法写入工程快照")
        staging = Path(temp) / "archive.zip"
        with zipfile.ZipFile(staging, "x", allowZip64=True) as package:
            package.write(copyfile, file.name)
            package.writestr(file.name + ".review/review.json", store.encode(doc))
            for path in sorted(attachments):
                package.write(store.safe_media(path), file.name + ".review/" + path)
        staging.rename(archive)
    return archive
