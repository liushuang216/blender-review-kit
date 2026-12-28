#!/bin/zsh
set -eu
cd "${0:A:h}"
export BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
if [[ ! -x "$BLENDER" ]]; then
    echo '请将 BLENDER 指向 Blender 5.3 或更新版的可执行文件。'
    exit 1
fi
[[ -f dist/Little-Hop.blend ]] || python3 tools/package.py
mkdir -p dist/practice
export TMPDIR="$PWD/dist/practice/"
cp -n dist/Little-Hop.blend dist/practice/Hop.blend || [[ -s dist/practice/Hop.blend ]]
extra=()
if [[ "${1:-}" == "--check-demo" ]]; then
    extra=(-- --check-demo)
fi
exec "$BLENDER" --factory-startup --disable-autoexec "$PWD/dist/practice/Hop.blend" --python "$PWD/tools/try_demo.py" "${extra[@]}"
