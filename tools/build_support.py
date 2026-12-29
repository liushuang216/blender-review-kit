"""Build only the allowlisted extension files, with the same version in every package."""

import os
import re
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "blender_review_kit"
BLENDER = (
    os.environ.get("BLENDER")
    or shutil.which("blender")
    or "/Applications/Blender.app/Contents/MacOS/Blender"
)
VERSION = re.search(
    r'^version = "([\d.]+)"$', (SOURCE / "blender_manifest.toml").read_text("utf8"), re.M
)[1]
DIST = ROOT / "dist"
EXTENSION = DIST / f"blender_review_kit-{VERSION}.zip"
SKILL = DIST / f"blender-review-skill-{VERSION}.zip"
MODULES = ("__init__", "api", "bridge", "hud", "motion", "photo", "schema", "store", "ui")
EXTENSION_FILES = ["blender_manifest.toml", *(m + ".py" for m in MODULES)]


def build(run):
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        for name in EXTENSION_FILES:
            shutil.copyfile(SOURCE / name, path / name)
        shutil.copyfile(ROOT / "LICENSE", path / "LICENSE")
        run(
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--command",
            "extension",
            "build",
            "--source-dir",
            str(path),
            "--output-filepath",
            str(EXTENSION),
        )
    run(
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        "--command",
        "extension",
        "validate",
        str(EXTENSION),
    )
