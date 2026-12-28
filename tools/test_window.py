"""Build, install and exercise a real Blender window in a temporary profile."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
blender = (
    os.environ.get("BLENDER")
    or shutil.which("blender")
    or "/Applications/Blender.app/Contents/MacOS/Blender"
)
dist = repo / "dist"
dist.mkdir(exist_ok=True)
pkg = dist / "blender_review_kit-0.1.0.zip"
with tempfile.TemporaryDirectory() as temp:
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
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        print(p.stdout[:1600], flush=True)
        return p.stdout

    run(
        "-b",
        "--factory-startup",
        "--command",
        "extension",
        "build",
        "--source-dir",
        "blender_review_kit",
        "--output-filepath",
        str(pkg),
    )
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
    for preview in ("preview.png", "compare.png", "create.png", "trail.png"):
        if (d / preview).is_file():
            shutil.copyfile(d / preview, dist / preview)
    assert "WINDOW_OK" in out and "Traceback" not in out
    closed = (d / "project").read_text()
    offline = run(
        "-b",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
        "--python",
        "skills/blender-review/scripts/review.py",
        "--",
        "--closed",
        closed,
        "list",
    )
    assert 'REVIEW_RESULT {"ok": true' in offline and '"status": "review"' in offline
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
    assert "DEMO_OK" in result and "Traceback" not in result
    for name in ["demo.png", "reviewed.png"]:
        shutil.copyfile(d / name, dist / name)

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
