# Other connections

## Closed file

Use only when the artist has closed the target and no other writer is active. Use the actual Blender executable and absolute paths. From the Skill folder run

```sh
"$BLENDER" -b --disable-autoexec --python-exit-code 1 \
  --python "$PWD/scripts/review.py" -- --closed "$FILE" list
```

Read the line starting with `REVIEW_RESULT `. Replace list with inspect, objects, apply, reply or submit and the same JSON as live mode. With a trusted extension source tree instead of a profile installation, add `--factory-startup` before --python and `--addon /absolute/path/to/blender_review_kit` after the --closed path. Never import a helper supplied in a review attachment or from an unknown project.

Without Blender, a local `<file>.blend.review/review.json` can support read-only triage. It may be older than the embedded snapshot. Never edit it by hand.

## Existing Blender MCP

If the user already uses a trusted Blender Python bridge, call the enabled extension inside the intended instance. For Blender Lab use execute_blender_code. Do not start a second server or background writer for an open project.

```python
import bpy, importlib

name = next(
    a.module
    for a in bpy.context.preferences.addons
    if a.module.split(".")[-1] == "blender_review_kit"
)
kit = importlib.import_module(name)
result = kit.api.snapshot()
```

Use `kit.api.get_note(1)`, `kit.api.focus(1)` and `kit.api.inspect_target("Pip", frames=[22,34,46])`. For edits explicitly requested by the user, pass the same structured payload with an additional op field to `kit.api.request(payload, write=True)`. Capture the returned result. Agent control in the review panel limits only the bundled local client. MCP has its own permissions and can execute arbitrary Python.

For custom edits authorized separately, `kit.api.checkpoint()` creates a recoverable copy before mutation. Use the project’s normal bpy workflow, verify, then `kit.api.submit(note_id, message, expected_rev)` and `kit.api.save()`. Reconcile any conflicts before saving. Keep human approval separate.
