"""One review log per project. Text is the portable snapshot, JSON a write-through journal."""

import copy
import hashlib
import json
import math
import os
import shutil
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import bpy

TEXT = "REVIEW.json"
STATES = {"open": "待处理", "review": "待复核", "done": "已通过"}
COLORS = {"open": (1, 0.54, 0.19, 1), "review": (0.23, 0.72, 1, 1), "done": (0.30, 0.86, 0.61, 1)}
MOVIES = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".exr"}
_cache = None
_file = None
_stamp = None
_error = ""


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)


def uid():
    return uuid.uuid4().hex


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + uid() + ".tmp")
    try:
        with tmp.open("x", encoding="utf8") as f:
            f.write(encode(data))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def folder():
    if not bpy.data.filepath:
        raise ValueError("请先保存 .blend 工程")
    return Path(bpy.data.filepath + ".review")


def safe_media(relative):
    if (
        not isinstance(relative, str)
        or Path(relative).parts[:1] != ("media",)
        or len(Path(relative).parts) != 2
        or chr(92) in relative
    ):
        raise ValueError("参考路径必须为 media 下的文件")
    root = folder().resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root / "media") or path.suffix.lower() not in IMAGES | MOVIES:
        raise ValueError("参考文件路径无效")
    return path


def empty():
    return dict(format="blender-review-kit/1", project=uid(), rev=0, serial=0, notes=[])


def validate(doc):
    if doc.get("format") != "blender-review-kit/1":
        raise ValueError("REVIEW.json 格式不匹配，已停止写入")
    for key in ("project", "rev", "serial", "notes"):
        if key not in doc:
            raise ValueError("审阅数据缺少 " + key)
    for n in doc["notes"]:
        if n["status"] not in STATES or not (
            -1048574 <= n["start"] <= n["focus"] <= n["end"] <= 1048574
        ):
            raise ValueError("批注时间或状态无效")
        for key in ("id", "text", "scene", "replies", "refs", "ink", "view", "target"):
            if key not in n:
                raise ValueError("批注缺少 " + key)
    return doc


def embed():
    block = bpy.data.texts.get(TEXT)
    if block is None:
        block = bpy.data.texts.new(TEXT)
    if block.library or block.filepath:
        raise ValueError("REVIEW.json 必须是工程内置文本")
    block.use_fake_user = True
    block.from_string(encode(_cache))


def reset():
    global _cache, _file, _stamp, _error
    _cache = None
    _file = _stamp = None
    _error = ""


def stamp(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def data():
    global _cache, _file, _stamp, _error
    if _error:
        raise ValueError(_error)
    if _cache is not None:
        return _cache
    try:
        _file = bpy.data.filepath
        block = bpy.data.texts.get(TEXT)
        if block and (block.library or block.filepath):
            raise ValueError("REVIEW.json 名称已被外部文本占用")
        doc = validate(json.loads(block.as_string())) if block else None
        if _file:
            path = folder() / "review.json"
            _stamp = stamp(path)
            if _stamp:
                journal = validate(json.loads(path.read_text("utf8")))
                if doc and doc["project"] != journal["project"]:
                    raise ValueError("同名工程的审阅编号不一致，请检查 .review 目录")
                if doc and doc["rev"] == journal["rev"] and doc != journal:
                    raise ValueError("工程和批注副本有冲突，请先备份并核对")
                if not doc or journal["rev"] > doc["rev"]:
                    doc = journal
        _cache = doc or empty()
        return _cache
    except Exception as e:
        _error = str(e)
        raise


def check_current():
    if _file and stamp(folder() / "review.json") != _stamp:
        raise ValueError("外部批注已变化，请重新打开工程")


def touching():
    return _cache is not None and _cache["rev"] > 0


def before_save():
    if touching():
        embed()


def after_save():
    global _file, _stamp
    if not _cache or not bpy.data.filepath or bpy.data.filepath == _file:
        return
    old = _file
    _file = bpy.data.filepath
    _stamp = None
    if not touching():
        return
    dest = folder() / "review.json"
    if dest.exists():
        raise ValueError("目标已有批注，未覆盖外部副本")
    if old:
        for n in _cache["notes"]:
            for r in n["refs"]:
                target = safe_media(r["path"])
                source = Path(old + ".review") / r["path"]
                if source.is_file() and not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
    atomic(dest, _cache)
    _stamp = stamp(dest)


@contextmanager
def edit(expected=None, persist=None):
    global _cache, _stamp
    original = data()
    if expected is not None and expected != original["rev"]:
        raise ValueError("批注已变化，请重新读取")
    if _file != bpy.data.filepath:
        raise ValueError("工程路径已更改，请重新打开")
    updated = copy.deepcopy(original)
    yield updated
    updated["rev"] += 1
    validate(updated)
    if _file:
        path = folder() / "review.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = path.with_suffix(".lock")
        try:
            lock.mkdir()
        except FileExistsError:
            raise ValueError("批注正在写入，稍后再试") from None
        try:
            if stamp(path) != _stamp:
                raise ValueError("外部批注已变化，请重新打开工程")
            if persist:
                # Hold the project lock through the .blend save. If Blender rejects
                # the write, leave both the embedded and external notes at the old rev.
                _cache = updated
                try:
                    embed()
                    persist()
                except Exception:
                    _cache = original
                    embed()
                    raise
            try:
                atomic(path, updated)
                _stamp = stamp(path)
            except OSError:
                if not persist:
                    raise
                # The .blend already committed. It will win over the older journal.
                from . import bridge

                bridge.warning = "工程已保存，批注副本暂时写入失败"
        finally:
            lock.rmdir()
    if _cache is not updated:
        _cache = updated
        embed()


def note(number, doc=None):
    item = next((n for n in (doc or data())["notes"] if n["id"] == number), None)
    if item is None:
        raise ValueError("未找到批注 #" + str(number))
    return item


def message(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 12000:
        raise ValueError("请填写 1–12000 字的说明")
    return text.strip()


def create(text, start, end, focus, view=None, target="", scene=None, expected=None, bone=""):
    if not all(math.isfinite(x) for x in (start, end, focus)) or not start <= focus <= end:
        raise ValueError("重点帧应位于所选区间内")
    with edit(expected) as d:
        d["serial"] += 1
        n = dict(
            id=d["serial"],
            text=message(text),
            start=start,
            end=end,
            focus=focus,
            scene=scene or bpy.context.scene.name,
            target=target,
            bone=bone,
            status="open",
            view=view,
            refs=[],
            ink=[],
            replies=[],
            created=int(time.time()),
        )
        d["notes"].append(n)
    return n["id"]


def respond(number, text, author="human", status="", expected=None, persist=None):
    with edit(expected, persist) as d:
        n = note(number, d)
        if author == "agent" and (status not in ("", "review") or n["status"] == "done"):
            raise ValueError("Agent 只能回复未关闭的批注或提交复核")
        n["replies"].append(
            dict(author=author, text=message(text), at=int(time.time()), status=status)
        )
        if status:
            n["status"] = status


def attachment(paths):
    out = []
    for p in paths:
        src = Path(p)
        suffix = src.suffix.lower()
        if suffix not in IMAGES | MOVIES or not src.is_file():
            raise ValueError("不支持的参考文件 " + src.name)
        rel = "media/" + uid() + suffix
        dest = safe_media(rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        out.append(dict(path=rel, name=src.name, video=suffix in MOVIES, start=0.0, end=0.0))
    return out


def seek(scene, frame):
    base = math.floor(frame)
    scene.frame_set(base, subframe=frame - base)
