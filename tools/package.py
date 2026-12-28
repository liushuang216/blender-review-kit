"""Build two installable archives and a demo without touching the active Blender profile."""

import hashlib
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
blender = (
    os.environ.get("BLENDER")
    or shutil.which("blender")
    or "/Applications/Blender.app/Contents/MacOS/Blender"
)
dist = root / "dist"
dist.mkdir(exist_ok=True)
entry = dist / "blender_review_kit-0.1.0.zip"
skill = dist / "blender-review-skill-0.1.0.zip"


def run(*args):
    subprocess.run(
        [
            blender,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            *args,
        ],
        cwd=root,
        check=True,
    )


run(
    "--command",
    "extension",
    "build",
    "--source-dir",
    "blender_review_kit",
    "--output-filepath",
    str(entry),
)
run("--command", "extension", "validate", str(entry))
run("--python", "tools/demo.py")
with zipfile.ZipFile(skill, "w", compression=zipfile.ZIP_DEFLATED) as z:
    for p in sorted((root / "skills/blender-review").rglob("*")):
        if p.is_file() and p.suffix in {".py", ".yaml", ".md"}:
            z.write(p, p.relative_to(root / "skills").as_posix())
    z.write(root / "LICENSE", "blender-review/LICENSE")
with (dist / "SHA256SUMS").open("w", encoding="utf8") as out:
    for p in [entry, skill, dist / "little-hop-demo.zip"]:
        with zipfile.ZipFile(p) as z:
            assert z.testzip() is None
            assert all("__pycache__" not in x for x in z.namelist())
        print(hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name, file=out)
