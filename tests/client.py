import json
import subprocess
import sys


def ask(op, **params):
    raw = subprocess.check_output(
        [sys.executable, sys.argv[1], "--session", sys.argv[2], op, json.dumps(params)],
        text=True,
        timeout=60,
    )
    return json.loads(raw)["result"]


snap = ask("list")
print("CLI", snap["blend"], snap["rev"], flush=True)
assert len(snap["notes"]) == 3
summary = ask("summary")
assert "ink" not in summary["notes"][0] and summary["rev"] == snap["rev"]
assert ask("get", id=1)["snapshot"].endswith(".png")
obj = ask("inspect", object="Cube", frames=[1, 24, 42])
patch = dict(
    id=1,
    rev=snap["rev"],
    project=snap["project"],
    object="Cube",
    message="已添加水平位移",
    fingerprint=obj["fingerprint"],
    keys=[
        dict(frame=f, channel="location", axis=0, value=v) for f, v in [(15, 0), (24, 0.8), (42, 0)]
    ],
)
assert ask("apply", **patch)["note"]["status"] == "review"
assert ask("list")["rev"] == snap["rev"] + 1
print("LIVE_OK", flush=True)
