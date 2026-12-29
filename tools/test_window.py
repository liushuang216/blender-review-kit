"""Build, install and exercise a real Blender window in a temporary profile."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from build_support import BLENDER as blender
from build_support import DIST as dist
from build_support import EXTENSION as pkg
from build_support import ROOT as repo
from build_support import build


def run_all():
    with tempfile.TemporaryDirectory() as temp:
        exercise_profile(temp)


def exercise_profile(temp):
    d = Path(temp).resolve()
    for sub in ("config", "extensions", "resources"):
        (d / sub).mkdir()
    env = dict(
        os.environ,
        HOME=str(d),
        USERPROFILE=str(d),
        BLENDER_USER_RESOURCES=str(d / "resources"),
        BLENDER_USER_CONFIG=str(d / "config"),
        BLENDER_USER_EXTENSIONS=str(d / "extensions"),
        TMPDIR=str(d),
        BRK_TMP=str(d),
        BRK_PYTHON=sys.executable,
    )

    def run(*args):
        p = subprocess.run(
            [blender, *args],
            env=env,
            cwd=repo,
            timeout=120,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        print("\n".join(x[:280] for x in p.stdout.splitlines()[-50:]), flush=True)
        p.check_returncode()
        return p.stdout

    build(run)
    run("-b", "--command", "extension", "install-file", "-r", "user_default", "--enable", str(pkg))
    run(
        "-b",
        "--python-expr",
        "import bpy; bpy.context.preferences.view.show_splash=False; bpy.ops.wm.save_userpref()",
    )
    if shutil.which("ffmpeg"):
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x180:r=24",
                "-t",
                "3",
                "-pix_fmt",
                "yuv420p",
                str(d / "sample.mp4"),
            ],
            check=True,
        )
    out = run(
        "--enable-event-simulate",
        "-noaudio",
        "-t",
        "3",
        "--python-exit-code",
        "1",
        "--python",
        "tests/window.py",
    )
    for preview in (
        "preview.png",
        "compare.png",
        "create.png",
        "trail.png",
        "still.png",
        "long.png",
        "review-image.png",
    ):
        if (d / preview).is_file():
            shutil.copyfile(d / preview, dist / preview)
    assert "WINDOW_OK" in out and "Traceback" not in out
    closed = (d / "project").read_text()

    def offline(op, source=False, **data):
        extra = ["--addon", str(repo / "blender_review_kit")] if source else []
        startup = ["--factory-startup"] if source else []
        result = run(
            "-b",
            *startup,
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            "skills/blender-review/scripts/review.py",
            "--",
            "--closed",
            closed,
            *extra,
            op,
            json.dumps(data),
        )
        response = json.loads(
            next(
                x[len("REVIEW_RESULT ") :]
                for x in result.splitlines()
                if x.startswith("REVIEW_RESULT ")
            )
        )
        assert response["ok"] and "Traceback" not in result
        return response["result"]

    snap = offline("list")
    assert (
        snap["notes"][0]["status"] == "open"
        and snap["notes"][0]["replies"][-1]["author"] == "human"
    )
    check = dict(object="Cube", frames=[14, 15, 24, 42, 43])
    before = offline("inspect", **check)
    assert abs(before["samples"][2]["location"][0] - 0.8) < 1e-5
    res = offline(
        "apply",
        project=snap["project"],
        rev=snap["rev"],
        id=1,
        message="减小位移",
        targets=[
            dict(
                object="Cube",
                fingerprint=before["fingerprint"],
                keys=[dict(frame=24, channel="location", axis=0, value=0.55)],
            )
        ],
    )
    assert res["saved"] == closed and res["note"]["status"] == "review"
    after = offline("inspect", source=True, **check)
    assert abs(after["samples"][2]["location"][0] - 0.55) < 1e-5
    for idx in (0, 1, 3, 4):
        assert before["samples"][idx] == after["samples"][idx]
    note = offline("get", id=1)
    assert note["status"] == "review" and note["snapshot"] == snap["notes"][0]["snapshot"]
    assert len(note["replies"]) == len(snap["notes"][0]["replies"]) + 1
    run(
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        closed,
        "--python-exit-code",
        "1",
        "--python-expr",
        "import bpy; assert bpy.context.workspace.name=='Director workspace'; print('WORKSPACE_OK')",
    )
    print("OFFLINE_EDIT_OK", flush=True)
    run("-b", "--factory-startup", "--python-exit-code", "1", "--python", "tools/demo.py")
    example = d / "Little-Hop.blend"
    shutil.copyfile(dist / example.name, example)
    result = run(
        "-noaudio",
        "-t",
        "3",
        "--disable-autoexec",
        str(example),
        "--python-exit-code",
        "1",
        "--python",
        "tests/demo_window.py",
    )
    for name in ["demo.png", "reviewed.png", "original.png"]:
        if (d / name).exists():
            shutil.copyfile(d / name, dist / name)
    assert "DEMO_OK" in result and "Traceback" not in result

    if sys.platform == "darwin":
        # Exercise the double-click launcher in a disposable checkout.
        sandbox = d / "demo-test"
        sandbox.mkdir()
        (sandbox / "dist").mkdir()
        shutil.copyfile(dist / example.name, sandbox / "dist" / example.name)
        shutil.copytree(repo / "blender_review_kit", sandbox / "blender_review_kit")
        shutil.copytree(repo / "tools", sandbox / "tools")
        entry = "试用动画审阅.command"
        shutil.copy2(repo / entry, sandbox / entry)
        trial = subprocess.run(
            [str(sandbox / entry), "--check-demo"],
            cwd=sandbox,
            env=env,
            timeout=45,
            capture_output=True,
            text=True,
            check=True,
        )
        print(trial.stdout)
        assert "LAUNCHER_OK" in trial.stdout and "Traceback" not in trial.stderr


if __name__ == "__main__":
    run_all()
