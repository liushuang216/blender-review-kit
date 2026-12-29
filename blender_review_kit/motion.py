"""Local-channel inspection and grouped animation edits. No file or transport access."""

import hashlib
import json
import math
from contextlib import contextmanager
from dataclasses import dataclass

import bpy

from . import store
from .schema import finite, frame

CHANNELS = ("location", "rotation_euler", "rotation_quaternion", "scale")


def _resolve(name, bone):
    if not isinstance(name, str) or not isinstance(bone, str):
        raise ValueError("对象和骨骼名称应为字符串")
    ob = bpy.context.scene.objects.get(name)
    if ob is None:
        raise ValueError("当前场景没有对象 " + name)
    target = ob
    if bone:
        target = ob.pose.bones.get(bone) if ob.pose else None
        if not target:
            raise ValueError("找不到姿态骨骼 " + bone)
    return ob, target


def _curves(ob, target):
    """Inspect just this bone's transforms, not every key on an armature."""
    anim = ob.animation_data
    if not anim or not anim.action or not anim.action_slot:
        return {}
    paths = {target.path_from_id(ch): ch for ch in CHANNELS}
    curves = {}
    for layer in anim.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(anim.action_slot)
            if not bag:
                continue
            for fc in bag.fcurves:
                if fc.data_path in paths:
                    key = (paths[fc.data_path], fc.array_index)
                    curves[key] = fc
    return curves


def _restriction(ob, curves):
    if ob.library or ob.override_library:
        return "外链或资产覆盖对象"
    anim = ob.animation_data
    if not anim:
        return ""
    if anim.drivers or anim.nla_tracks:
        return "驱动或 NLA 轨道"
    action = anim.action
    if action and (
        action.library
        or action.asset_data
        or len(action.slots) > 1
        or len(action.layers) > 1
        or action.users - int(action.use_fake_user) > 1
        or not anim.action_slot
    ):
        return "共享、多层或资产动作"
    if any(c.modifiers or c.sampled_points for c in curves.values()):
        return "有修改器或已采样的曲线"
    return ""


def _vector(target):
    return {k: list(getattr(target, k)) for k in CHANNELS}


def _digest(obj, target, curves):
    state = hashlib.sha256()

    def add(value):
        state.update(json.dumps(value, allow_nan=False, separators=(",", ":")).encode())

    scene = bpy.context.scene
    add(
        (
            store.data()["project"],
            scene.name,
            obj.name,
            target.name,
            obj.parent.name if obj.parent else None,
            target.rotation_mode,
            scene.frame_current,
            scene.frame_subframe,
            _vector(target),
        )
    )
    for key, fc in sorted(curves.items()):
        add((key, fc.lock, fc.mute, fc.extrapolation))
        for k in fc.keyframe_points:
            add(
                (
                    list(k.co),
                    list(k.handle_left),
                    list(k.handle_right),
                    k.interpolation,
                    k.handle_left_type,
                    k.handle_right_type,
                )
            )
    return state.hexdigest()


def inspect_target(obj, bone="", frames=()):
    if not isinstance(frames, (tuple, list)) or len(frames) > 100 or not all(map(frame, frames)):
        raise ValueError("每次最多查看 100 个合法帧")
    ob, target = _resolve(obj, bone)
    curves = _curves(ob, target)
    reason = _restriction(ob, curves)
    if reason and frames:
        raise ValueError(reason + "，请用项目工作流进行求值")
    # Never scrub the artist's playhead for a read. A frame_set can discard an
    # unkeyed pose even when the original frame is restored afterwards.
    samples = []
    for f in frames:
        sample = _vector(target)
        for (ch, axis), fc in curves.items():
            if (
                not fc.mute
                and not (fc.group and fc.group.mute)
                and fc.is_valid
                and fc.keyframe_points
            ):
                sample[ch][axis] = fc.evaluate(f)
        samples.append(dict(frame=f, **sample))
    scene = bpy.context.scene
    return dict(
        object=obj,
        bone=bone,
        scene=scene.name,
        frame=scene.frame_current + scene.frame_subframe,
        mode=target.rotation_mode,
        current=_vector(target),
        samples=samples,
        restriction=reason,
        fingerprint=_digest(ob, target, curves),
    )


def _keys(note, target, keys, curves):
    if not isinstance(keys, list) or not 1 <= len(keys) <= 500:
        raise ValueError("每次提交 1–500 个关键帧分量")
    seen = set()
    for k in keys:
        if not isinstance(k, dict) or set(k) != {"frame", "channel", "axis", "value"}:
            raise ValueError("请使用 frame、channel、axis、value 指定关键帧")
        f, ch, i, val = (k[kname] for kname in ("frame", "channel", "axis", "value"))
        if ch not in CHANNELS or type(i) is not int or not 0 <= i < len(getattr(target, ch)):
            raise ValueError("无效动画通道")
        if not finite(val) or abs(val) > 1e6:
            raise ValueError("数值越界")
        if ch.startswith("rotation") and (
            target.rotation_mode == "AXIS_ANGLE"
            or (ch == "rotation_quaternion") != (target.rotation_mode == "QUATERNION")
        ):
            raise ValueError("旋转通道与目标旋转模式不一致")
        locks = getattr(target, "lock_" + ch.split("_")[0])
        if ch == "rotation_quaternion":
            locked = target.lock_rotation_w if i == 0 else locks[i - 1]
        else:
            locked = locks[i]
        fc = curves.get((ch, i))
        if locked or (
            fc and (fc.lock or fc.mute or (fc.group and (fc.group.lock or fc.group.mute)))
        ):
            raise ValueError("该通道已锁定或静音")
        if not frame(f) or not note["start"] <= f <= note["end"]:
            raise ValueError("修改超出标注时间范围")
        if (f, ch, i) in seen:
            raise ValueError("重复关键帧")
        seen.add((f, ch, i))


def _guards(curves, keys):
    result = []
    for ch, i in sorted({(k["channel"], k["axis"]) for k in keys}):
        curve = curves.get((ch, i))
        points = [p.co.x for p in curve.keyframe_points] if curve else []
        times = [k["frame"] for k in keys if k["channel"] == ch and k["axis"] == i]
        for sign in (-1, 1):
            edge = min(times) if sign < 0 else max(times)
            if any(sign * (t - edge) > 1e-5 for t in points):
                continue
            if frame(edge + sign):
                result.append(dict(channel=ch, axis=i, frame=edge + sign))
    return result


@dataclass
class Edit:
    ob: object
    target: object
    keys: list
    guards: list
    previous: dict

    def where(self):
        return dict(object=self.ob.name, bone="" if self.ob == self.target else self.target.name)


def prepare(note, changes):
    if bpy.context.mode not in ("OBJECT", "POSE"):
        raise ValueError("请退出编辑模式后再提交")
    if not isinstance(changes, list) or not 1 <= len(changes) <= 32:
        raise ValueError("一次提交需要 1–32 个目标")
    result = []
    seen = set()
    for spec in changes:
        if not isinstance(spec, dict) or set(spec) - {"object", "bone", "keys", "fingerprint"}:
            raise ValueError("每个目标请提供 object、可选 bone、fingerprint 和 keys")
        name, bone = spec["object"], spec.get("bone", "")
        if note["target"] and name != note["target"]:
            raise ValueError("对象与批注目标不符")
        if note.get("bone") and bone != note["bone"]:
            raise ValueError("骨骼与批注目标不符")
        ob, target = _resolve(name, bone)
        if (name, bone) in seen:
            raise ValueError("请合并同一目标的关键帧")
        seen.add((name, bone))
        curves = _curves(ob, target)
        reason = _restriction(ob, curves)
        if reason:
            raise ValueError(name + " 有" + reason + "，请用专用脚本处理")
        if spec["fingerprint"] != _digest(ob, target, curves):
            raise ValueError("目标或当前帧发生变化，请重新检查")
        # Sampling the motion path will scrub the timeline. Preserve unkeyed
        # overrides on animated target channels by declining to scrub them.
        for (channel, axis), curve in curves.items():
            if curve.mute or (curve.group and curve.group.mute) or not curve.keyframe_points:
                continue
            evaluated = curve.evaluate(bpy.context.scene.frame_current_final)
            current = getattr(target, channel)[axis]
            if not math.isclose(evaluated, current, rel_tol=1e-5, abs_tol=1e-5):
                raise ValueError(f"{name} 的 {channel} 当前值和曲线不符，请先确认并保存手调姿态")
        keys = spec["keys"]
        _keys(note, target, keys, curves)
        result.append(Edit(ob, target, keys, _guards(curves, keys), _vector(target)))
    if sum(len(e.keys) for e in result) > 500:
        raise ValueError("一次最多 500 个关键帧分量")
    return result


def _sample(scene, edits, frames):
    paths = [[] for e in edits]
    for f in frames:
        store.seek(scene, f)
        for edit, path in zip(edits, paths):
            ob = edit.ob
            pos = (
                ob.matrix_world.translation
                if edit.target == ob
                else ob.matrix_world @ edit.target.tail
            )
            path.append(list(pos))
    return paths


def _process(scene, edits, what):
    by_frame = {}
    for edit in edits:
        items = edit.keys + edit.guards if what != "guard" else edit.guards
        for k in items:
            by_frame.setdefault(k["frame"], []).append((edit.target, k))
    for f, items in sorted(by_frame.items()):
        store.seek(scene, f)
        for target, k in items:
            ch, i = k["channel"], k["axis"]
            vec = getattr(target, ch)
            if what == "guard":
                k["value"] = vec[i]
            elif what == "insert":
                vec[i] = k["value"]
                if not target.keyframe_insert(data_path=ch, index=i, frame=f):
                    raise ValueError("关键帧写入失败")
            elif not math.isclose(vec[i], k["value"], abs_tol=0.00001, rel_tol=0.00001):
                raise ValueError(f"F{f:g} {target.name} {ch} 关键帧回读不符")


@dataclass
class Swap:
    ob: object
    had_data: bool
    original: object
    original_name: str
    fake: bool


def _swap(ob):
    anim = ob.animation_data
    orig = anim.action if anim else None
    state = Swap(ob, anim is not None, orig, orig.name if orig else "", orig and orig.use_fake_user)
    if orig:
        work = orig.copy()
        try:
            anim.action = work
            orig.name = "Review prior " + store.uid()
            orig.use_fake_user = False
            work.name = state.original_name
            work.use_fake_user = state.fake
        except Exception:
            anim.action = orig
            bpy.data.actions.remove(work)
            orig.name = state.original_name
            orig.use_fake_user = state.fake
            raise
    return state


def _undo(s):
    anim = s.ob.animation_data
    if not anim:
        return
    failed = anim.action
    if s.had_data:
        anim.action = s.original
    else:
        s.ob.animation_data_clear()
    if failed and failed != s.original:
        failed.use_fake_user = False
        if not failed.users:
            bpy.data.actions.remove(failed)
    if s.original:
        s.original.name = s.original_name
        s.original.use_fake_user = s.fake


@contextmanager
def stage(edits, note):
    """One reversible action swap per object, including edits to many bones on one rig."""
    scene = bpy.context.scene
    old = scene.frame_current + scene.frame_subframe
    swaps = {}
    start = max(-1048574, note["start"] - 1)
    end = min(1048574, note["end"] + 1)
    steps = max(1, min(32, math.ceil(end - start)))
    frames = sorted({start + i * (end - start) / steps for i in range(steps + 1)} | {note["focus"]})
    try:
        _process(scene, edits, "guard")
        before = _sample(scene, edits, frames)
        for edit in edits:
            if edit.ob.name not in swaps:
                swaps[edit.ob.name] = _swap(edit.ob)
        _process(scene, edits, "insert")
        _process(scene, edits, "verify")
        after = _sample(scene, edits, frames)
        store.seek(scene, old)
        yield [
            dict(frames=frames, before=a, after=b, **e.where())
            for a, b, e in zip(before, after, edits)
        ]
    except Exception:
        for swap in reversed(list(swaps.values())):
            _undo(swap)
        store.seek(scene, old)
        for e in edits:
            for name, value in e.previous.items():
                setattr(e.target, name, value)
        raise
    for s in swaps.values():
        if s.original and not s.original.users:
            bpy.data.actions.remove(s.original)
