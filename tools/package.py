"""Build an extension, a portable Skill and a demo with a neutral home directory."""

import hashlib
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

from build_support import BLENDER, DIST, EXTENSION, EXTENSION_FILES, ROOT, SKILL, build


def package():
    with tempfile.TemporaryDirectory() as temp:
        # Blender can store the home directory in its default file-browser state.
        home = Path.home().anchor if os.name == "nt" else "/tmp"
        env = dict(
            os.environ,
            HOME=home,
            USERPROFILE=home,
            BLENDER_USER_RESOURCES=temp,
            BLENDER_USER_CONFIG=temp,
            BLENDER_USER_EXTENSIONS=temp,
        )

        def run(*args):
            subprocess.run([BLENDER, *args], env=env, cwd=ROOT, check=True)

        build(run)
        run(
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            "tools/demo.py",
        )

    skill_files = (
        "SKILL.md",
        "references/connections.md",
        "agents/openai.yaml",
        "scripts/review.py",
    )
    with zipfile.ZipFile(SKILL, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in skill_files:
            z.write(ROOT / "skills" / "blender-review" / name, "blender-review/" + name)
        z.write(ROOT / "LICENSE", "blender-review/LICENSE")

    expected = {
        EXTENSION: {*EXTENSION_FILES, "LICENSE"},
        SKILL: {"blender-review/" + s for s in (*skill_files, "LICENSE")},
        DIST / "little-hop-demo.zip": {"Little-Hop.blend"},
    }
    checks = []
    for path, names in expected.items():
        with zipfile.ZipFile(path) as z:
            if z.testzip() or set(z.namelist()) != names or len(z.namelist()) != len(names):
                raise ValueError(f"Invalid package contents in {path.name}: {z.namelist()}")
        checks.append(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n")
    (DIST / "SHA256SUMS").write_text("".join(checks), encoding="utf8")


if __name__ == "__main__":
    package()
