"""An embedded project snapshot plus a recoverable journal for unsaved reviews."""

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

from . import schema
from .schema import IMAGES, MOVIES, STATES, message, validate

__all__ = ["STATES", "IMAGES", "MOVIES", "message", "validate"]
TEXT = "REVIEW.json"
COLORS = {
    "open": (1, 0.54, 0.19, 1),
    "review": (0.23, 0.72, 1, 1),
    "done": (0.30, 0.86, 0.61, 1),
    "archived": (0.51, 0.55, 0.58, 1),
}
_cache = None
_file = None
_stamp = None
_disk = None
_error = ""
_warning = ""


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)


def uid():
    return uuid.uuid4().hex


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + uid() + ".tmp")
    blob = encode(data).encode("utf8")
    try:
        with tmp.open("xb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return hashlib.sha256(blob).digest()


def folder(filepath=None):
    filename = filepath or bpy.data.filepath
    if not filename:
        raise ValueError("请先保存 .blend 工程")
    root = Path(str(filename) + ".review")
    if root.is_symlink():
        raise ValueError("审阅目录不可使用符号链接")
    return root


def safe_media(relative, filepath=None):
    path = schema.media_path(relative)
    root = folder(filepath)
    dest = root / path
    if (
        dest.parent.is_symlink()
        or dest.is_symlink()
        or dest.resolve().parent != root.resolve() / "media"
    ):
        raise ValueError("参考文件不在本工程的 media 目录内")
    return dest


def empty():
    return dict(format=schema.FORMAT, project=uid(), rev=0, serial=0, notes=[])


def _block():
    block = bpy.data.texts.get(TEXT)
    if block and (block.library or block.filepath):
        raise ValueError("REVIEW.json 名称已被外部文本占用")
    return block


def embed():
    block = _block() or bpy.data.texts.new(TEXT)
    block.use_fake_user = True
    block.from_string(encode(_cache))


def _file_id(path):
    if path:
        try:
            st = Path(path).stat()
            return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
        except FileNotFoundError:
            pass
    return None


def reset():
    global _cache, _file, _disk, _stamp, _error, _warning
    _cache = None
    _file = getattr(bpy.data, "filepath", None)
    _disk = _file_id(_file)
    _stamp = None
    _error = _warning = ""


def _journal(path):
    if path.is_symlink():
        raise ValueError("批注文件不可使用符号链接")
    try:
        blob = path.read_bytes()
    except FileNotFoundError:
        return None, None
    return blob, hashlib.sha256(blob).digest()


def data():
    global _cache, _file, _disk, _stamp, _error
    if _error:
        raise ValueError(_error)
    if _cache is not None:
        return _cache
    try:
        if _file is None:
            _file = bpy.data.filepath
            _disk = _file_id(_file)
        block = _block()
        doc = validate(json.loads(block.as_string())) if block else None
        if _file:
            blob, _stamp = _journal(folder(_file) / "review.json")
            if blob is not None:
                journal = validate(json.loads(blob))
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
    if _file != bpy.data.filepath:
        raise ValueError("工程路径已更改，请重新打开")
    if _file:
        if _file_id(_file) != _disk:
            raise ValueError("磁盘上的 .blend 已更改，请先核对工程，避免覆盖")
        if _journal(folder() / "review.json")[1] != _stamp:
            raise ValueError("外部批注已变化，请重新打开工程")


def before_save():
    # Save As may be the first use of the extension in this window.
    if _cache is None and (
        bpy.data.texts.get(TEXT) or (_file and (folder(_file) / "review.json").is_file())
    ):
        data()
    if _cache and _cache["rev"]:
        embed()


def after_save(path=None):
    global _file, _disk, _stamp, _warning
    if not bpy.data.filepath:
        return
    # A checkpoint or exported copy did not refresh the open file on disk.
    if path and Path(path) != Path(bpy.data.filepath):
        return
    _disk = _file_id(bpy.data.filepath)
    if bpy.data.filepath == _file:
        return
    old = _file
    _file = bpy.data.filepath
    _stamp = None
    if not _cache or not _cache["rev"]:
        return
    dest = folder() / "review.json"
    if dest.exists():
        raise ValueError("目标已有批注，未覆盖外部副本")
    missing = 0
    if old:
        for rel in set(schema.resources(_cache)):
            target = safe_media(rel)
            source = safe_media(rel, old)
            if not source.is_file():
                missing += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                with source.open("rb") as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
            elif not same_content(source, target):
                raise ValueError("另存目标有不同的同名附件，已停止复制")
    _stamp = atomic(dest, _cache)
    if missing:
        _warning = f"另存时缺少 {missing} 个附件，请检查原工程"


@contextmanager
def _locked():
    # The OS releases advisory locks on process exit, including a crashed Blender.
    root = folder()
    root.mkdir(exist_ok=True)
    path = root / "writer.lock"
    if path.is_symlink() or (root / "review.lock").exists():
        raise ValueError("请检查外部批注写入锁")
    with path.open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt

                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise ValueError("另一个窗口正在保存批注，请稍后重试") from e
        yield


@contextmanager
def edit(expected=None, persist=None):
    global _cache, _stamp, _warning
    original = data()
    if expected is not None and expected != original["rev"]:
        raise ValueError("批注已变化，请重新读取")
    check_current()
    updated = copy.deepcopy(original)
    yield updated
    updated["rev"] += 1
    validate(updated)
    if not _file:
        if persist:
            raise ValueError("请先保存 .blend 工程")
        _cache = updated
        try:
            embed()
        except Exception:
            _cache = original
            raise
        return
    with _locked():
        check_current()
        _cache = updated
        try:
            embed()
            if persist:
                persist()
            try:
                _stamp = atomic(folder() / "review.json", updated)
                _warning = ""
            except OSError:
                if not persist:
                    raise
                _warning = "工程已保存，批注副本暂时写入失败"
        except Exception:
            _cache = original
            embed()
            raise


def note(number, doc=None):
    if type(number) is not int:
        raise ValueError("批注编号应为整数")
    item = next((n for n in (doc or data())["notes"] if n["id"] == number), None)
    if item is None:
        raise ValueError("未找到批注 #" + str(number))
    return item


def create(text, start, end, focus, view=None, target="", scene=None, expected=None, bone=""):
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
        if author == "agent" and (
            status not in ("", "review") or n["status"] not in ("open", "review")
        ):
            raise ValueError("Agent 只能回复未关闭的批注或提交复核")
        n["replies"].append(
            dict(author=author, text=message(text), at=int(time.time()), status=status)
        )
        if status == "archived" and n["status"] != "archived":
            n["previous_status"] = n["status"]
        elif status and status != "archived":
            n.pop("previous_status", None)
        if status:
            n["status"] = status


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def same_content(left, right):
    return left.stat().st_size == right.stat().st_size and digest(left) == digest(right)


def attachment(paths):
    """Copy once per content hash. Two notes may use different excerpts of one clip."""
    files = list(map(Path, paths))
    for src in files:
        if src.suffix.lower() not in IMAGES | MOVIES or not src.is_file():
            raise ValueError("不支持的参考文件 " + src.name)
    result = []
    for src in files:
        suffix = src.suffix.lower()
        rel = "media/" + digest(src) + suffix
        dest = safe_media(rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            tmp = dest.with_suffix("." + uid() + ".tmp")
            try:
                shutil.copyfile(src, tmp)
                if digest(tmp) != dest.stem:
                    raise ValueError("文件在复制过程中有变化，请重试")
                os.replace(tmp, dest)
            finally:
                tmp.unlink(missing_ok=True)
        elif digest(dest) != dest.stem:
            raise ValueError("工程附件与已有副本不符，请先核对")
        result.append(dict(path=rel, name=src.name, video=suffix in MOVIES, start=0.0, end=0.0))
    return result


def seek(scene, frame):
    base = math.floor(frame)
    scene.frame_set(base, subframe=frame - base)
