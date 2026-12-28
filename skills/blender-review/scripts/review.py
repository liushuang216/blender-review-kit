"""Run with plain Python for a live session, or via Blender --python for closed files."""

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path


def sessions():
    root = Path.home() / ".blender-review-kit" / "sessions"
    found = []
    for file in root.glob("*/session.json"):
        try:
            info = json.loads(file.read_text("utf8"))
            if (
                info["heartbeat"] > time.time() - 18
                and info["expires"] > time.time()
                and info["session"] == file.parent.name
            ):
                found.append((file.parent, info))
        except (OSError, KeyError, ValueError):
            continue
    return found


def live(which, payload, timeout):
    matches = [p for p, d in sessions() if not which or d["session"] == which]
    if len(matches) != 1:
        raise ValueError("Expected one active project. Run sessions, then specify --session ID.")
    path = matches[0] / uuid.uuid4().hex
    deadline = time.time() + timeout
    payload["expires"] = deadline
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf8")
    os.replace(tmp, path.with_suffix(".request"))
    reply = path.with_suffix(".response")
    while time.time() < deadline:
        if reply.is_file():
            data = json.loads(reply.read_text("utf8"))
            reply.unlink()
            return data
        time.sleep(0.1)
    raise TimeoutError("Result unknown. Inspect notes and scene before retrying.")


def offline(path, payload, addon):
    import importlib

    import bpy

    if addon:
        # Only load trusted code shipped with the Skill or this repository.
        sys.path.insert(0, str(Path(addon).resolve().parent))
        kit = importlib.import_module(Path(addon).name)
        kit.register()
    else:
        name = next(
            (
                x.module
                for x in bpy.context.preferences.addons
                if x.module.split(".")[-1] == "blender_review_kit"
            ),
            None,
        )
        if not name:
            raise ValueError(
                "Enable Blender Review Kit or supply --addon /path/to/blender_review_kit"
            )
        kit = importlib.import_module(name)
    path = Path(path).resolve(strict=True)
    if any(Path(s["blend"]).resolve() == path for _, s in sessions()):
        raise ValueError("File has a live session. Use its session ID.")
    if payload["op"] == "focus":
        raise ValueError("focus needs an interactive session")
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    if Path(bpy.data.filepath).resolve() != path:
        raise ValueError("Could not open the requested file")
    result = kit.api.request(payload, write=True)
    return {"ok": True, "result": result, "rev": kit.store.data()["rev"]}


def main(args):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--session")
    group.add_argument(
        "--closed", help="Absolute path of an explicitly closed file. Run inside Blender."
    )
    parser.add_argument(
        "--addon", help="Trusted extension source directory for a factory-startup run"
    )
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument(
        "op",
        choices=["sessions", "list", "objects", "inspect", "focus", "reply", "submit", "apply"],
    )
    parser.add_argument(
        "payload", nargs="?", default="{}", help="JSON, @request.json or - for stdin"
    )
    a = parser.parse_args(args)
    if a.op == "sessions":
        return {"ok": True, "result": [s for _, s in sessions()]}
    raw = a.payload
    if raw.startswith("@"):
        raw = Path(raw[1:]).read_text("utf8")
    if raw == "-":
        raw = sys.stdin.read()
    payload = json.loads(raw)
    payload["op"] = a.op
    if a.closed:
        return offline(a.closed, payload, a.addon)
    return live(a.session, payload, a.timeout)


if __name__ == "__main__":
    inside = "bpy" in sys.modules
    try:
        args = sys.argv[sys.argv.index("--") + 1 :] if inside else sys.argv[1:]
        response = main(args)
    except Exception as e:
        response = {"ok": False, "error": str(e)}
    print(
        ("REVIEW_RESULT " if inside else "") + json.dumps(response, ensure_ascii=False), flush=True
    )
    if not response["ok"]:
        if inside:
            raise RuntimeError(response["error"])
        sys.exit(1)
