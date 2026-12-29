# Blender Review Kit

Leave frame notes, drag out a range, draw arrows, attach a motion reference, then review changes inside the same Blender project. The add-on UI currently uses Simplified Chinese. You can review without a server or an AI account.

[中文说明](../README.md) · [Latest release](https://github.com/liushuang216/blender-review-kit/releases/latest) · [Agent guide](../skills/blender-review/SKILL.md)

## Try the sample

1. In Blender 5.3 or later, open **Preferences → Add-ons → Install from Disk**. Select the release archive named `blender_review_kit-<version>.zip` and enable it.
2. Unzip `little-hop-demo.zip` separately and open `Little-Hop.blend`. Click **审阅** in the 3D View header or sidebar. Select note #1. It asks for a higher jump at frame 34 while keeping takeoff and landing fixed.
3. Try **循环** to loop the range. Stop, select #1 and press **保存画面** to keep an annotated still. Use **回看** to compare it against later changes.
4. Optionally unzip `blender-review-skill-<version>.zip` in the skills directory of a local agent that can run Python 3.9+. Choose **只读连接** for inspection or **Agent 编辑** to permit changes. Copy the task for #1 and paste it into the agent. The button only copies text.
5. Toggle **前后轨迹对照** to compare the old path in orange with the new path in blue. Use **通过** to approve or **回复** to return feedback.

![The saved original appears next to the revised jump in Blender](original.jpg)

## Controls

| Control | Operation |
|---|---|
| 批注此帧 | Comment on the current frame. Clear the object field for an unbound note |
| Bottom bar | Click to seek, drag to select a range, drag either white handle to edit a selected range. Hold Shift to create a new note over an existing one |
| 局部 / 整片 | Zoom into the selected note or return to the full animation |
| 画笔 / 箭头 / 圈选 | Draw a stroke, arrow or ellipse. Finish with Esc or right click |
| 添加图片 / 视频 | Copy one or more local references beside the project. Click the filename for a silent inset, the clock for a time span in seconds, or the arrows to switch sides |
| 待处理 / 待复核 / 已通过 | Filter open, submitted or accepted notes. Use the archive icon to hide or restore a note |
| Export icon | Package the current Blender file, review data, saved stills and referenced media, including archived notes |

## Project and access

Save a new file once. Reviews are journaled beside it under `<name>.blend.review/`. A normal save embeds the latest notes as a `REVIEW.json` text block. Media stays in the adjacent folder. Use the export icon to hand off a project and include any linked assets, textures or caches separately.

Connections are optional and expire after an hour. Local processes under the same OS account can use a connection. Writes save all pending edits in the open file. Allow one writer at a time. Successful agent writes retain the two latest hidden recovery files beside the project. See [live, offline and MCP connections](../skills/blender-review/references/connections.md) for the access model.

The built-in editing API handles ordinary object and pose-bone transform keys. It checks the project revision, target fingerprint and annotated range. It can add protective neighbor keys where a curve has no boundary. Check adjacent motion and contact visually. Shared actions, linked data, drivers and NLA may need a project-specific workflow. Acceptance stays with the reviewer.

Tested on Blender 5.3.1 on Apple Silicon macOS. See [the project README](../README.md) for build commands and the [license](../LICENSE).
