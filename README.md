# Blender Review Kit

在 Blender 视口里拖选动画区间、圈出问题、附上动作参考。动画师或本机 Agent 可以沿用同一个工程修改，逐条回复，由你复核通过。日常审片只需要 Blender。

[下载最新版本](https://github.com/liushuang216/blender-review-kit/releases/latest) · [English quick start](docs/quickstart.en.md) · [Agent Skill](skills/blender-review/SKILL.md)

![在 Blender 里复核 Little Hop 的跳跃，橙线为原轨迹，蓝线为本次提交](docs/reviewed.jpg)

## 三步试用

1. 从 [Releases](https://github.com/liushuang216/blender-review-kit/releases/latest) 下载 `blender_review_kit-0.2.0.zip`。打开 Blender 5.3 或更新版，进入「偏好设置 → 插件 → 右上角菜单 → 从磁盘安装」，直接选择 ZIP 并启用。升级后重启 Blender。
2. 下载并解压 `little-hop-demo.zip`，打开 `Little-Hop.blend`。点 3D 视口顶栏的「审阅」，或按 N 找到「审阅」页签。点第 1 条批注，循环观察 F22 起跳到 F46 落地。停止循环，点「保存画面」留下一张带箭头的原图。
3. 要交给本机 Agent，另下载 `blender-review-skill-0.2.0.zip`。解压并将整个 `blender-review` 目录放进 Agent 的 Skills 目录。Codex 可用 `~/.codex/skills/`。在 Blender 点「Agent 编辑」，确认写入权限，点「复制 #1 修改任务」，把文字粘贴给支持本机执行的 Agent。也可以直接描述需求。

> 用 $blender-review 处理练习工程的第 1 条批注，把 Pip 在 F34 的高度改为 2.6。保持起落位置和时刻，修改后交给我复核。其他意见先别动。

点「回看」对照原图。点「前后轨迹对照」，看两条弧线在平台处是否重合。满意就通过，需要修改就回复并退回。示例的第 2、3 条分别处于待复核和已通过状态，方便试用筛选。

**Mac 源码试用**　双击 [试用动画审阅.command](试用动画审阅.command)。启动器使用独立 Blender 进程，在 `dist/practice` 建一次练习工程，以后沿用它。首次运行需要 Python 3。默认程序为 `/Applications/Blender.app`，可用环境变量 `BLENDER` 指定可执行文件。若系统阻止双击，可先检查脚本，再从仓库根目录运行 `zsh 试用动画审阅.command`。

## 在自己的工程里审片

| 想做什么 | 操作 |
|---|---|
| 批注一帧 | 暂停后点「批注此帧」。同一帧可留多条。默认关联选中的对象或姿态骨骼，可在弹窗清空 |
| 批注一段 | 在视口底部审阅条拖选，区间含首尾帧。播放头落在区间内时作为重点帧，否则用拖动起点。支持手输小数帧 |
| 调整范围 | 选中批注，拖彩条任一白色端点，确认后保存。太窄时点「局部」或用铅笔编辑。按住 Shift 可以在已有标记上新建批注 |
| 定位与循环 | 单击空处跳帧，单击标记恢复重点帧和视角。前后箭头按时间跳至下一条匹配批注。循环期间暂用批注范围，停止或保存时恢复原预览范围 |
| 画出问题 | 画笔、箭头、圈选可连续画，右键或 Esc 结束。回转箭头撤销最后一笔。换角度或离开重点帧时隐藏笔迹 |
| 保留修改前的样子 | 点「保存画面」保存重点帧的可见视口和笔迹，点「回看」并排比较。可更新或移除。只在主动点击时截取，画中画和审阅条不进图。视口比例变化会影响笔迹对齐 |
| 附图片或参考视频 | 点「添加图片 / 视频」可多选，点文件名开关画中画，左右箭头换边。点时钟设置起止秒，结束填 0 表示片尾。从批注起帧开始同步，短片段循环。画中画无声，格式取决于 Blender 解码能力 |
| 复核与归档 | 橙色待处理、蓝色待复核、绿色已通过。回复可退回，已通过也能重开。点归档图标收起一条意见，从筛选栏最右侧恢复原状态 |

![在底部拖选后填写区间意见，同时播放参考视频](docs/range.jpg)

## 保存与交接

先保存一次 `.blend`。每次提交批注或松开画笔，插件更新内存中的 `REVIEW.json` 文本块，并自动写入旁边的 `项目名.blend.review/review.json`。正常保存工程时，文本块随文件保存。下次打开会读取同一项目中修订较新的记录。检测到冲突时先核对两个版本。尚未保存的新工程只能在内存中暂存意见。

**给别人看**　点面板下方的导出图标，在工程旁生成 ZIP，包含当前工程快照、批注、仍被引用的图片、视频和保存画面。归档批注也在其中，发送前请检查内容。外链模型、贴图、缓存等其他工程依赖仍按原有工作流交接。只传一个 .blend 前记得保存，接收方能读到批注，外部附件要另带。

**另存与容量**　使用「另存为」时，插件会复制引用的附件。新导入的相同内容、相同扩展名的文件共用一份媒体副本，各条批注可分别截取不同时段。移除引用后保留磁盘文件，导出时跳过未引用的附件。离线移动时一起带上同名 .review 目录。

## Agent 接入

| 模式 | 用法 |
|---|---|
| 只读 | 「只读连接」允许同一系统用户的本机程序读取批注和场景。查询常规局部关键帧曲线时不移动播放头 |
| 当前窗口 | 暂停播放，点「Agent 编辑」。复制选中意见的任务给 Agent。待处理意见可提交关键帧，其他状态默认复制为分析任务 |
| 离线 | 确认文件已关闭后，用 Blender 后台进程运行同一份 [Skill 脚本](skills/blender-review/scripts/review.py) |
| 已有 MCP | 通过已有、可信的 Blender Python 桥调用插件 API。配置示例见 [连接说明](skills/blender-review/references/connections.md) |

本机连接默认关闭，使用用户目录下的临时文件传递限定的 JSON 请求。无需网络端口、云端服务或模型密钥。点「断开」、退出审阅、切换文件或一小时到期后关闭。连接权限面向同一系统账号，不限于特定 Agent。只在信任同账号程序时开启写入。复制任务只写入剪贴板。外部 MCP 的权限由其独立管理。

**写入会保存整个当前工程，包括手动修改。** 保持一个工程只有一个写入者。结构化提交校验工程编号、批注修订、目标指纹、锁定状态、帧范围和磁盘变更。同一条批注最多同时提交 32 个目标、合计 500 个关键帧分量。绑定对象的批注只允许那个对象，指定骨骼后只允许该骨骼。需要多根骨骼联动时只关联骨架对象。提交后由人验收。

支持物体或姿态骨骼的局部位移、缩放和旋转。轨迹采样会临时切换帧，请先为要保留的手动姿态打好关键帧。目标动画通道当前值与曲线不符时会停止提交。没有相邻关键帧时，可在边缘外一帧补原值，防止单帧改动延伸到全片。曲线插值仍可能改变邻帧。轨迹显示提交时物体原点或骨骼尾端的世界空间采样，多个目标可切换查看。纯旋转、约束、材质和最终画面要另行目测。共享或多层动作、NLA、驱动、链接数据等复杂情况可能需要项目专用处理。详细调用见 [SKILL.md](skills/blender-review/SKILL.md)。

每次本机 Agent 写入前在工程旁生成隐藏恢复点，成功后保留最近两个。文件名为 `.文件名.blend.brk-时间戳.blend`，独立于 Blender 自己的 .blend1。可从恢复点另存新名称并检查。附件仍在原工程同名的 .review 目录内。大工程请预留保存空间。

## 开发与测试

使用 Python 3.9+ 和 Blender 5.3+。本版实测环境为 Apple Silicon Mac 上的 Blender 5.3.1。构建脚本读取 BLENDER 环境变量，也会在 PATH 和 macOS 默认安装位置查找。

```sh
export BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
python3 -m unittest discover -s tests -p 'test_*.py'
for test in roundtrip bones grouped storage; do
  "$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 --python "tests/$test.py" || exit 1
done
python3 tools/test_window.py
python3 tools/package.py
```

窗口测试使用临时配置，安装 ZIP 后模拟鼠标，验证长时间轴、画笔、截图、导出、在线和离线连续修改、示例轨迹及 Mac 启动器。检测到 ffmpeg 时会生成无声参考片段。构建产物与 SHA256SUMS 在 `dist/`。许可证见 [GPL-3.0-or-later](LICENSE)。
