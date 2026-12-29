"""Checks shared by the journal and the embedded text. No Blender dependency."""

import math
from pathlib import PurePosixPath

FORMAT = "blender-review-kit/1"
STATES = {"open": "待处理", "review": "待复核", "done": "已通过", "archived": "已归档"}
MOVIES = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif", ".exr"}
MIN_FRAME, MAX_FRAME = -1048574, 1048574


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def frame(x):
    return finite(x) and MIN_FRAME <= x <= MAX_FRAME


def check(condition, field):
    if not condition:
        raise ValueError("审阅数据无效，请检查 " + field)


def message(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 12000 or "\0" in text:
        raise ValueError("请填写 1–12000 字的说明")
    return text.strip()


def media_path(value):
    if not isinstance(value, str) or any(c in value for c in ("\\", ":", "\0")):
        raise ValueError("参考文件路径无效")
    path = PurePosixPath(value)
    if (
        len(path.parts) != 2
        or path.parts[0] != "media"
        or value != path.as_posix()
        or path.suffix.lower() not in MOVIES | IMAGES
    ):
        raise ValueError("参考文件必须位于 media 目录内")
    return path


def clip_times(start, end, duration=None):
    if not finite(start) or not finite(end) or start < 0 or (end != 0 and end <= start):
        raise ValueError("起始秒需非负，结束秒需晚于起始（0 表示片尾）")
    if duration and (start >= duration or end > duration + 0.001):
        raise ValueError(f"选择超出视频时长 {duration:.3f} 秒")


def vector(v, n):
    return isinstance(v, (list, tuple)) and len(v) == n and all(finite(x) for x in v)


def check_view(view):
    if view is None:
        return
    check(isinstance(view, dict) and view["perspective"] in ("ORTHO", "PERSP", "CAMERA"), "视角")
    for k, n in (("rotation", 4), ("pivot", 3), ("offset", 2)):
        check(vector(view[k], n), k)
    check(all(finite(view[k]) for k in ("distance", "lens", "zoom")), "镜头")
    check(isinstance(view.get("camera", ""), str), "摄影机")


def check_note(n):
    for k in ("scene", "target", "status", "text"):
        check(isinstance(n[k], str), k)
    check(isinstance(n.get("bone", ""), str), "骨骼")
    check(n["status"] in STATES and n["scene"], "状态或场景")
    message(n["text"])
    check(
        all(frame(n[k]) for k in ("start", "focus", "end"))
        and n["start"] <= n["focus"] <= n["end"],
        "重点帧和起止范围",
    )
    check_view(n["view"])
    for k in ("ink", "refs", "replies"):
        check(isinstance(n[k], list), k)
    for stroke in n["ink"]:
        check(
            stroke["kind"] in ("pen", "circle", "arrow")
            and len(stroke["points"]) >= 2
            and all(vector(pt, 2) for pt in stroke["points"]),
            "笔迹",
        )
    for reply in n["replies"]:
        check(reply["author"] in ("agent", "human"), "回复人")
        message(reply["text"])
    for ref in n["refs"]:
        path = media_path(ref["path"])
        check(
            isinstance(ref["name"], str) and ref["video"] is (path.suffix.lower() in MOVIES),
            "参考文件",
        )
        clip_times(ref["start"], ref["end"])
    if "previous_status" in n:
        check(n["previous_status"] in ("open", "review", "done"), "归档前状态")
    extra = n.get("more_trails", [])
    check(isinstance(extra, list) and (not extra or n.get("trail")), "轨迹列表")
    for trail in ([n["trail"]] if "trail" in n else []) + extra:
        check(
            isinstance(trail.get("object", ""), str) and isinstance(trail.get("bone", ""), str),
            "轨迹目标",
        )
        check(len(trail["frames"]) >= 2 and all(finite(f) for f in trail["frames"]), "轨迹帧")
        for k in ("before", "after"):
            check(
                len(trail[k]) == len(trail["frames"]) and all(vector(p, 3) for p in trail[k]),
                "轨迹点",
            )
    if n.get("snapshot"):
        check(media_path(n["snapshot"]).suffix == ".png", "批注画面")
        check(frame(n.get("snapshot_frame", n["focus"])), "画面帧号")


def validate(doc):
    try:
        check(isinstance(doc, dict) and doc.get("format") == FORMAT, "REVIEW.json 格式")
        check(isinstance(doc["project"], str) and bool(doc["project"]), "工程编号")
        check(all(type(doc[k]) is int and doc[k] >= 0 for k in ("rev", "serial")), "修订号")
        check(isinstance(doc["notes"], list), "批注列表")
        seen = set()
        for n in doc["notes"]:
            i = n["id"]
            check(type(i) is int and 0 < i <= doc["serial"] and i not in seen, "批注编号")
            seen.add(i)
            check_note(n)
    except (KeyError, TypeError, IndexError, OverflowError, AttributeError) as exc:
        raise ValueError(f"批注数据损坏或缺少字段（{exc}）") from exc
    return doc


def resources(doc):
    for n in doc["notes"]:
        if n.get("snapshot"):
            yield n["snapshot"]
        for r in n["refs"]:
            yield r["path"]
