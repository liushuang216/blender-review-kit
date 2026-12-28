"""Public Python API shared by the UI, structured local requests and MCP."""

import copy
import hashlib
import math
import time
from pathlib import Path

import bpy

from . import store

CHANNELS = {"location", "rotation_euler", "scale", "rotation_quaternion"}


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


def _target(obj, bone):
    ob = bpy.context.scene.objects.get(obj)
    if ob is None:
        raise ValueError("当前场景没有该对象")
    target = ob
    if bone:
        target = ob.pose.bones.get(bone) if ob.pose else None
        if not target:
            raise ValueError("找不到姿态骨骼")
    return ob, target


def _curves(ob):
    anim = ob.animation_data
    if not anim or not anim.action:
        return []
    curves = []
    for layer in anim.action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    curves.append(
                        (
                            fc.data_path,
                            fc.array_index,
                            fc.mute,
                            [
                                (
                                    list(k.co),
                                    list(k.handle_left),
                                    list(k.handle_right),
                                    k.interpolation,
                                )
                                for k in fc.keyframe_points
                            ],
                        )
                    )
    return curves


def vector(target):
    return {k: list(getattr(target, k)) for k in sorted(CHANNELS)}


def inspect_target(obj, bone="", frames=()):
    if (
        not isinstance(frames, (tuple, list))
        or len(frames) > 100
        or any(not isinstance(f, (int, float)) or not -1048574 <= f <= 1048574 for f in frames)
    ):
        raise ValueError("每次最多查看 100 帧")
    ob, target = _target(obj, bone)
    scene = bpy.context.scene
    old = scene.frame_current + scene.frame_subframe
    samples = []
    try:
        for f in frames:
            store.seek(scene, f)
            samples.append({"frame": f, **vector(target)})
    finally:
        if frames:
            store.seek(scene, old)
    state = [
        store.data()["project"],
        scene.name,
        obj,
        bone,
        target.rotation_mode,
        _curves(ob),
        old,
        vector(target),
    ]
    return dict(
        object=obj,
        bone=bone,
        scene=scene.name,
        frame=old,
        mode=target.rotation_mode,
        current=vector(target),
        samples=samples,
        fingerprint=hashlib.sha256(store.encode(state).encode()).hexdigest(),
    )


def checkpoint():
    if not bpy.data.filepath:
        raise ValueError("请先保存工程")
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
    backups = sorted(
        p
        for p in latest.parent.iterdir()
        if p.name.startswith(prefix) and p.suffix == ".blend" and p.stem[len(prefix) :].isdigit()
    )
    for path in backups[:-2]:
        try:
            path.unlink()
        except OSError:
            pass


def save():
    if not bpy.data.filepath or "FINISHED" not in bpy.ops.wm.save_as_mainfile(
        filepath=bpy.data.filepath, check_existing=False, relative_remap=False
    ):
        raise ValueError("工程保存失败，请检查文件权限和剩余空间")


def _check_keys(n, target, keys):
    if not isinstance(keys, list) or not 1 <= len(keys) <= 500:
        raise ValueError("每次提交 1–500 个关键帧分量")
    seen = set()
    for k in keys:
        f, ch, i, val = (k[name] for name in ("frame", "channel", "axis", "value"))
        if ch not in CHANNELS or type(i) is not int or not 0 <= i < len(getattr(target, ch)):
            raise ValueError("无效动画通道")
        if not isinstance(val, (float, int)) or not math.isfinite(val) or abs(val) > 1e6:
            raise ValueError("数值越界")
        if ch.startswith("rotation") and (
            target.rotation_mode == "AXIS_ANGLE"
            or (ch == "rotation_quaternion") != (target.rotation_mode == "QUATERNION")
        ):
            raise ValueError("旋转通道与目标旋转模式不一致")
        locks = getattr(target, "lock_" + ch.split("_")[0])
        if (
            ch == "rotation_quaternion"
            and (target.lock_rotation_w if i == 0 else locks[i - 1])
            or ch != "rotation_quaternion"
            and locks[i]
        ):
            raise ValueError("该通道已锁定")
        if not isinstance(f, (float, int)) or not n["start"] <= f <= n["end"]:
            raise ValueError("修改超出标注时间范围")
        if (f, ch, i) in seen:
            raise ValueError("重复关键帧")
        seen.add((f, ch, i))


def _guards(ob, target, keys):
    """Keep new channels from extrapolating a single value over the whole film."""
    existing = {}
    for path, axis, _mute, points in _curves(ob):
        existing[path, axis] = [p[0][0] for p in points]
    guards = []
    for channel, i in sorted({(k["channel"], k["axis"]) for k in keys}):
        points = existing.get((target.path_from_id(channel), i), [])
        frames = [k["frame"] for k in keys if k["channel"] == channel and k["axis"] == i]
        for sign in (-1, 1):
            edge = min(frames) if sign < 0 else max(frames)
            if any(sign * (f - edge) > 1e-5 for f in points):
                continue
            frame = edge + sign
            if -1048574 <= frame <= 1048574:
                guards.append(dict(channel=channel, axis=i, frame=frame))
    return guards


def _trail(scene, ob, target, frames):
    result = []
    for f in frames:
        store.seek(scene, f)
        pos = ob.matrix_world.translation if target == ob else ob.matrix_world @ target.tail
        result.append(list(pos))
    return result


def apply_patch(number, rev, message, obj, bone, fingerprint, keys):
    """One explicit local-space target per request. Never interpret code or generic RNA paths."""
    d = store.data()
    n = store.note(number)
    scene = bpy.context.scene
    if rev != d["rev"] or n["status"] != "open" or n["scene"] != scene.name:
        raise ValueError("批注或场景已变化，请重新读取")
    if n["target"] and obj != n["target"]:
        raise ValueError("对象与批注指定的目标不符")
    if n.get("bone") and n["bone"] != bone:
        raise ValueError("骨骼与批注指定的目标不符")
    if not isinstance(fingerprint, str) or fingerprint != inspect_target(obj, bone)["fingerprint"]:
        raise ValueError("目标或当前帧发生变化，请重新检查")
    ob, target = _target(obj, bone)
    anim = ob.animation_data
    original = anim.action if anim else None
    if (
        bpy.context.mode not in ("OBJECT", "POSE")
        or ob.library
        or ob.override_library
        or (anim and (anim.drivers or anim.nla_tracks))
        or (
            original
            and (
                original.library
                or len(original.slots) > 1
                or len(original.layers) > 1
                or original.users - int(original.use_fake_user) > 1
            )
        )
    ):
        raise ValueError("该对象有共享、分层、驱动或外部数据，需交给动画师或专用脚本处理")
    _check_keys(n, target, keys)
    store.message(message)
    if bpy.context.screen and bpy.context.screen.is_animation_playing:
        raise ValueError("请暂停播放后再提交修改")
    guards = _guards(ob, target, keys)
    backup = checkpoint()
    old_time = scene.frame_current + scene.frame_subframe
    previous = vector(target)
    # Write on a copy. Rollback reattaches the untouched action if Blender rejects a key.
    try:
        for k in guards:
            store.seek(scene, k["frame"])
            k["value"] = getattr(target, k["channel"])[k["axis"]]
        start, end = n["start"] - 1, n["end"] + 1
        steps = min(32, math.ceil(end - start))
        frames = sorted(
            {start + i * (end - start) / steps for i in range(steps + 1)} | {n["focus"]}
        )
        before = _trail(scene, ob, target, frames)
        if original:
            prior_name = original.name
            working = original.copy()
            anim.action = working
            if not original.users:
                original.name = "BRK prior " + store.uid()
                working.name = prior_name
            working.use_fake_user = False
        for k in sorted(keys + guards, key=lambda x: x["frame"]):
            f, ch, i = k["frame"], k["channel"], k["axis"]
            store.seek(scene, f)
            getattr(target, ch)[i] = k["value"]
            if not target.keyframe_insert(data_path=ch, index=i, frame=f):
                raise ValueError("关键帧写入失败")
        store.seek(scene, old_time)
        for k in keys:
            store.seek(scene, k["frame"])
            actual = getattr(target, k["channel"])[k["axis"]]
            if not math.isclose(actual, k["value"], abs_tol=0.00001, rel_tol=1e-5):
                raise ValueError("关键帧回读不符")
        store.seek(scene, old_time)
        after = _trail(scene, ob, target, frames)
        store.seek(scene, old_time)
        with store.edit(rev, persist=save) as updated:
            row = store.note(number, updated)
            row["status"] = "review"
            row["trail"] = dict(frames=frames, before=before, after=after)
            row["replies"].append(
                dict(
                    author="agent",
                    text=message,
                    at=int(time.time()),
                    status="review",
                    guards=guards,
                )
            )
    except Exception:
        if ob.animation_data:
            failed = ob.animation_data.action
            ob.animation_data.action = original
            if failed and failed != original and not failed.users:
                bpy.data.actions.remove(failed)
            if original and "prior_name" in locals():
                original.name = prior_name
        for k, v in previous.items():
            setattr(target, k, v)
        store.seek(scene, old_time)
        raise
    if original and not original.users:
        bpy.data.actions.remove(original)
    prune(backup)
    return {"saved": bpy.data.filepath, "backup": str(backup), "note": get_note(number)}


def request(payload, write=False):
    """Allowlist for both transports. Calls never accept filenames or Python source."""
    op = payload["op"]
    d = store.data()
    if op == "list":
        return snapshot()
    if op == "objects":
        return [{"name": o.name, "type": o.type} for o in bpy.context.scene.objects]
    if op == "inspect":
        return inspect_target(payload["object"], payload.get("bone", ""), payload.get("frames", []))
    if not write:
        raise ValueError("此会话只读")
    if payload.get("project") != d["project"] or payload.get("rev") != d["rev"]:
        raise ValueError("工程或版本不匹配，请重新读取")
    if op == "focus":
        return focus(payload["id"])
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
        if n["status"] == "done":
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
    attachments = {ref["path"] for note in doc["notes"] for ref in note["refs"]}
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
