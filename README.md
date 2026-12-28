# Blender Review Kit

在 Blender 里圈出问题、拖选动画区间、附上参考视频，交给动画师或 Agent 修改。每条意见都有自己的讨论和复核状态。日常审片只需要 Blender，不用浏览器、模型密钥或 MCP。

![Little Hop 实际复核画面，橙线是原轨迹，蓝线是提交后的轨迹](docs/reviewed.jpg)

## 先试一次

**在 Mac 上用源码试用**　安装 Blender 5.3 或更新版后，双击根目录的 [试用动画审阅.command](试用动画审阅.command)。默认使用 /Applications/Blender.app，可用 BLENDER 指定程序路径。首次运行需要 Python 3，启动器会在 dist/practice 下建立练习文件。后续沿用它。插件只在这个独立的 Blender 进程中加载。若系统阻止双击，先检查脚本内容，再在仓库根目录运行 `zsh 试用动画审阅.command`。

**日常安装**　从 [Releases](https://github.com/liushuang216/blender-review-kit/releases/latest) 下载三个独立文件。

| 文件 | 用途 |
|---|---|
| `blender_review_kit-0.1.0.zip` | Blender 偏好设置 → 插件 → 右上角菜单 → 从磁盘安装，直接选择 ZIP 并启用 |
| `blender-review-skill-0.1.0.zip` | 可选。解压后将整个 blender-review 目录放进所用 Agent 的 Skills 目录。Codex 可用 ~/.codex/skills/ |
| `little-hop-demo.zip` | 解压后打开 Little-Hop.blend，点击 3D 视口顶栏「审阅」，选择第 1 条 |

用示例的第 1 条练习。先点「循环」观察机器人从 F22 起跳到 F46 落地，再停止循环并点回 F34。要让本机 Agent 改动画，点「Agent 编辑」，在支持本地执行的 Agent 中使用下列请求。

> 用 $blender-review 处理当前练习工程的第 1 条批注，把 Pip 在 F34 的高度改为 2.6，保持起落位置和时刻，修改后交给我复核。其他意见先别动。

点「前后轨迹对照」，看橙色旧轨迹和蓝色新轨迹是否在两个平台处重合。满意就通过，不满意就回复并退回。示例的第 2、3 条是预设的复核与通过状态，便于体验筛选。

## 审阅操作

- **单帧**　暂停后点「批注此帧」。同帧可写多条意见。可选中对象或姿态骨骼后创建，也可在弹窗清空目标。
- **区间**　在视口底部的审阅条上拖选。已有播放头落在区间内时自动作为重点帧，否则用拖动的起点。手动输入也支持小数帧。单击空处跳帧，单击彩条定位，Shift 单击新建。点「局部」放大当前段，铅笔图标修改范围和正文。
- **定位和笔迹**　点批注恢复重点帧和观察角度。画笔、箭头、圈选均可连续画，右键或 Esc 收笔。回转箭头撤掉最后一笔。笔迹绑定记录时的视角和归一化屏幕位置，换角度时隐藏。视口比例变化会影响对齐。
- **视频和图片**　可多选，文件会复制到工程旁边。点文件名在视口显示或收起，左右箭头换边。视频时钟设置起止秒，0 结尾表示片尾。播放从批注起帧开始同步，短片段循环，画中画无声。实际格式取决于 Blender 解码能力。移除引用会保留磁盘副本。
- **复核**　橙色待处理、蓝色待复核、绿色已通过。意见可以回复和重开。结构化关键帧提交会保存一组世界空间采样，显示物体原点或骨骼尾端的移动轨迹。它适合对比位移，纯旋转和材质变化仍需看画面。

![拖选范围和参考视频界面](docs/range.jpg)

## 工程保存与交接

先保存一次 .blend。每次提交批注或松开画笔，插件会更新内存中的 REVIEW.json 文本块，并写入旁边的 `项目名.blend.review/review.json`。正常保存工程时文本块随文件保存。重新打开时读取同项目的较新版本，发现同版冲突就停止写入。只传单个 .blend 前先保存，外部参考素材需要另带。

点面板底部的导出图标，生成包含当前工程快照、审阅 JSON 和用到的参考附件的 ZIP。外链模型、贴图、缓存和其他工程素材按原有 Blender 工作流另行交接。未保存的全新工程只能在内存中暂存批注。

## Agent 接入

| 模式 | 用法 |
|---|---|
| 查看 | 「只读连接」允许同一系统用户的本机程序读取审阅信息和场景，采样后恢复播放头 |
| 修改当前窗口 | 暂停播放，点「Agent 编辑」。一次处理一个目标，可读写物体或姿态骨骼的局部位移、缩放和旋转关键帧 |
| 离线 | 确认文件已关闭后，用 Blender 后台进程运行同一份 Skill 脚本 |
| 已有 MCP | 通过可信 Python 桥调用插件 API。接入示例见 [连接说明](skills/blender-review/references/connections.md) |

本机连接默认关闭，通过用户目录下的临时文件传递限定的 JSON 请求。没有网络端口，不接受任意 Python。点「断开」、退出审阅、切换文件或一小时到期后关闭。连接是本机账号级权限。不要在不信任同账号程序时开启写入。外部 MCP 的权限独立管理。

**写入会保存整个当前工程，包括其他手动修改。** 保持同一个文件只有一个写入者。修改需要当前工程编号和批注版本，动画另校验目标指纹和帧范围。Agent 只能交给人复核。没有相邻关键帧时插件可在边缘外一帧补原值，防止单帧改动延伸到全片。曲线插值仍可能改变邻帧，需要连看前后动作。共享或多层动作、NLA、驱动和链接数据等复杂情况可能拒绝直接提交，需要项目专用处理。详细调用和输入格式见 [SKILL.md](skills/blender-review/SKILL.md)。

每次本机写入前在工程旁生成隐藏恢复点，成功后保留最近两个。它们是 `.文件名.blend.brk-时间戳.blend`，独立于 Blender 自己的 .blend1。可从恢复点另存新名称并检查，不要直接覆盖较新的侧边批注文件。大工程请预留保存空间。

## 开发与测试

使用 Python 3.9+ 和 Blender 5.3+。本版实测环境为 macOS 上的 Blender 5.3.1。构建脚本可读取 BLENDER 环境变量，也会在 PATH 和 macOS 默认安装位置查找。

```sh
export BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
"$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 --python tests/roundtrip.py
"$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 --python tests/bones.py
python3 tools/test_window.py
python3 tools/package.py
```

窗口测试使用独立临时配置，打开测试窗口并模拟鼠标，安装 ZIP 后验证区间、画笔、实时消息、离线读取、示例轨迹和 Mac 启动器。若机器上有 ffmpeg 就生成一段测试视频检查画中画。构建产物与校验文件在 dist。许可证见 [GPL-3.0-or-later](LICENSE)。
