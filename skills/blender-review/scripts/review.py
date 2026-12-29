"""Run with plain Python for a live session, or via Blender --python for closed files."""

import argparse
import json
import math
import os
import sys
import time
import uuid
from pathlib import Path


def sessions(include_slow=False):
    root = Path.home() / ".blender-review-kit" / "sessions"
    found = []
    for file in root.glob("*/session.json"):
        try:
            if file.is_symlink() or file.parent.is_symlink() or file.stat().st_size > 65536:
                continue
            info = json.loads(file.read_text("utf8"))
            if (
                isinstance(info, dict)
                and isinstance(info["blend"], str)
                and Path(info["blend"]).is_absolute()
                and type(info["write"]) is bool
                and type(info["pid"]) is int
                and math.isfinite(info["heartbeat"])
                and math.isfinite(info["expires"])
                and (include_slow or info["heartbeat"] > time.time() - 18)
                and info["expires"] > time.time()
                and info["session"] == file.parent.name
                and uuid.UUID(hex=info["session"]).hex == info["session"]
            ):
                found.append((file.parent, info))
        except (OSError, KeyError, ValueError, TypeError, OverflowError):
            continue
    return found


def live(which, payload, timeout):
    matches = [p for p, d in sessions() if not which or d["session"] == which]
    if len(matches) != 1:
        raise ValueError("Expected one active project. Run sessions, then specify --session ID.")
    if not 1 <= timeout <= 3600:
        raise ValueError("Choose a timeout between 1 and 3600 seconds.")
    path = matches[0] / uuid.uuid4().hex
    deadline = time.time() + timeout
    payload["expires"] = deadline
    tmp = path.with_suffix(".tmp")
    blob = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf8")
    if len(blob) > 512000:
        raise ValueError("Request exceeds the 512000 byte limit.")
    try:
        tmp.write_bytes(blob)
        os.replace(tmp, path.with_suffix(".request"))
    finally:
        tmp.unlink(missing_ok=True)
    reply = path.with_suffix(".response")
    while time.time() < deadline:
        if reply.is_file() and not reply.is_symlink():
            data = json.loads(reply.read_text("utf8"))
            reply.unlink()
            return data
        if not (path.parent / "session.json").is_file():
            raise ConnectionError("Session closed. Check project state before retrying.")
        time.sleep(0.1)
    raise TimeoutError("Result unknown. Inspect notes and scene before retrying.")


def offline(path, payload, addon):
    import importlib

    import bpy

    if not bpy.app.background:
        raise ValueError("Use --closed only from a separate background Blender process.")
    if addon:
        # Only load trusted code shipped with the Skill or this repository.
        source = Path(addon).resolve(strict=True)
        if source.name != "blender_review_kit" or not (source / "blender_manifest.toml").is_file():
            raise ValueError("Choose a trusted blender_review_kit add-on directory.")
        sys.path.insert(0, str(source.parent))
        kit = importlib.import_module(source.name)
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
    if not path.is_file() or path.suffix.lower() != ".blend":
        raise ValueError("Expected a .blend file.")
    if any(Path(s["blend"]).resolve() == path for _, s in sessions(include_slow=True)):
        raise ValueError("File has a live session. Use its session ID.")
    if payload["op"] == "focus":
        raise ValueError("focus needs an interactive session")
    # Blender writes the process's current workspaces back on save. Even in
    # background mode, load the artist's layout to preserve it on round-trip.
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
    if Path(bpy.data.filepath).resolve() != path:
        raise ValueError("Could not open the requested file")
    result = kit.api.request(payload, write=True)
    response = {"ok": True, "result": result, "rev": kit.store.data()["rev"]}
    if getattr(kit.store, "_warning", ""):
        response["warning"] = kit.store._warning
    return response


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
        choices=[
            "sessions",
            "summary",
            "get",
            "list",
            "objects",
            "bones",
            "inspect",
            "focus",
            "reply",
            "submit",
            "apply",
        ],
    )
    parser.add_argument(
        "payload", nargs="?", default="{}", help="JSON, @request.json or - for stdin"
    )
    a = parser.parse_args(args)
    if a.addon and not a.closed:
        raise ValueError("--addon requires --closed")
    if a.op == "sessions":
        return {"ok": True, "result": [s for _, s in sessions()]}
    raw = a.payload
    if raw.startswith("@"):
        raw = Path(raw[1:]).read_text("utf8")
    if raw == "-":
        raw = sys.stdin.read()
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object.")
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
