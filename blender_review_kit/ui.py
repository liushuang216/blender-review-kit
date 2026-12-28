"""Native 3D View sidebar, note editor, range gestures and annotation tools."""

import math
from pathlib import Path

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)
from bpy.types import Operator, Panel

from . import bridge, hud, store
from .hud import state as S

_keymaps = []
_handle = None


def redraw(ctx):
    if ctx.screen:
        for area in ctx.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def reset():
    hud.reset()


def stop_loop(ctx):
    if S.loop:
        scene = bpy.data.scenes.get(S.loop[0])
        if scene:
            _, use, start, end = S.loop
            scene.frame_preview_start = start
            scene.frame_preview_end = end
            scene.use_preview_range = use
            if ctx.screen and ctx.screen.is_animation_playing:
                bpy.ops.screen.animation_cancel(restore_frame=False)
        S.loop = None


def select(ctx, number, jump=True):
    n = store.note(number)
    if n["scene"] != ctx.scene.name:
        raise ValueError("请先切换场景到 " + n["scene"])
    if number != S.selected:
        hud.clear_media()
        S.trails = False
        stop_loop(ctx)
    S.selected = number
    if jump:
        store.seek(ctx.scene, n["focus"])
        hud.restore(ctx, n["view"])
    redraw(ctx)


def fail(op, exc):
    op.report({"ERROR"}, str(exc))
    return {"CANCELLED"}


def times(n):
    if n["start"] == n["end"]:
        return f"F{n['focus']:g}"
    return f"F{n['start']:g} – {n['end']:g}"


class BRK_OT_note(Operator):
    bl_idname = "brk.note"
    bl_label = "审阅意见"
    bl_description = "按当前帧或时间段创建一条独立批注"
    text: StringProperty(name="意见", maxlen=12000)
    start: FloatProperty(name="起始", precision=3)
    end: FloatProperty(name="结束", precision=3)
    focus: FloatProperty(name="重点帧", precision=3)
    target: StringProperty(name="对象")
    bone: StringProperty(name="骨骼")
    number: IntProperty(default=0, options={"SKIP_SAVE"})
    ranged: BoolProperty(default=False, options={"SKIP_SAVE"})
    revision: IntProperty(default=-1, options={"SKIP_SAVE"})

    def invoke(self, ctx, event):
        try:
            self.revision = store.data()["rev"]
            if self.number:
                n = store.note(self.number)
                for k in ("text", "start", "end", "focus", "target", "bone"):
                    setattr(self, k, n.get(k, ""))
            else:
                self.text = ""
                self.target = ctx.object.name if ctx.object and ctx.object.select_get() else ""
                self.bone = ctx.active_pose_bone.name if ctx.active_pose_bone else ""
                if not self.ranged:
                    self.start = self.end = self.focus = (
                        ctx.scene.frame_current + ctx.scene.frame_subframe
                    )
            return ctx.window_manager.invoke_props_dialog(
                self,
                width=445,
                title="编辑批注" if self.number else "新增批注",
                confirm_text="保存批注",
            )
        except Exception as e:
            return fail(self, e)

    def draw(self, ctx):
        box = self.layout
        box.textbox(
            self,
            "text",
            text="",
            initial_visible_lines=4,
            placeholder="希望怎样调整？可稍后添加笔迹或参考",
        )
        row = box.row(align=True)
        for k in ("start", "focus", "end"):
            row.prop(self, k)
        box.prop_search(self, "target", ctx.scene, "objects", text="关联对象")
        obj = ctx.scene.objects.get(self.target)
        if obj and obj.pose:
            box.prop_search(self, "bone", obj.pose, "bones", text="姿态骨骼")
        box.label(text="对象可清空。重点帧会同时记录视角。", icon="INFO")

    def execute(self, ctx):
        try:
            rev = self.revision if self.revision >= 0 else None
            obj = ctx.scene.objects.get(self.target)
            bone = self.bone if obj and obj.pose and self.bone in obj.pose.bones else ""
            if not self.start <= self.focus <= self.end:
                raise ValueError("请将重点帧放在起止帧之间")
            if self.number:
                number = self.number
                with store.edit(rev) as d:
                    n = store.note(number, d)
                    n.update(
                        text=store.message(self.text),
                        start=self.start,
                        end=self.end,
                        focus=self.focus,
                        target=self.target,
                        bone=bone,
                        status="open",
                    )
            else:
                number = store.create(
                    self.text,
                    self.start,
                    self.end,
                    self.focus,
                    hud.capture(ctx),
                    self.target,
                    expected=rev,
                    bone=bone,
                )
            S.enabled = True
            S.filter = "all"
            S.page = 0
            select(ctx, number)
            return {"FINISHED"}
        except Exception as e:
            return fail(self, e)


class BRK_OT_reply(Operator):
    bl_idname = "brk.reply"
    bl_label = "回复"
    text: StringProperty(name="回复")
    reopen: BoolProperty(name="退回待处理", default=False)
    number: IntProperty()

    def invoke(self, ctx, event):
        self.number = S.selected
        self.text = ""
        self.reopen = store.note(S.selected)["status"] != "open"
        return ctx.window_manager.invoke_props_dialog(self, width=410)

    def draw(self, ctx):
        self.layout.textbox(self, "text", text="", initial_visible_lines=4, placeholder="补充意见")
        self.layout.prop(self, "reopen")

    def execute(self, ctx):
        try:
            store.respond(self.number, self.text, "human", "open" if self.reopen else "")
            redraw(ctx)
            return {"FINISHED"}
        except Exception as e:
            return fail(self, e)


class BRK_OT_attach(Operator):
    bl_idname = "brk.attach"
    bl_label = "添加参考"
    bl_description = "复制图片和视频到当前工程旁的附件目录，可多选"
    directory: StringProperty(subtype="DIR_PATH")
    files: CollectionProperty(type=bpy.types.OperatorFileListElement)
    filter_glob: StringProperty(
        default=";".join("*" + s for s in sorted(store.MOVIES | store.IMAGES)), options={"HIDDEN"}
    )
    number: IntProperty(options={"HIDDEN"})

    def invoke(self, ctx, event):
        if not bpy.data.filepath:
            return fail(self, "请先保存工程")
        self.number = S.selected
        ctx.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, ctx):
        try:
            with store.edit() as d:
                n = store.note(self.number, d)
                n["refs"].extend(
                    store.attachment([Path(self.directory) / f.name for f in self.files])
                )
            redraw(ctx)
            return {"FINISHED"}
        except Exception as e:
            return fail(self, e)


class BRK_OT_trim(Operator):
    bl_idname = "brk.trim"
    bl_label = "选择参考视频区间（秒）"
    index: IntProperty()
    start: FloatProperty(name="起始秒", min=0, precision=3)
    end: FloatProperty(name="结束秒 · 0 表示片尾", min=0, precision=3)

    def invoke(self, ctx, event):
        self.number = S.selected
        ref = store.note(S.selected)["refs"][self.index]
        self.start, self.end = ref["start"], ref["end"]
        return ctx.window_manager.invoke_props_dialog(self)

    def draw(self, ctx):
        self.layout.prop(self, "start")
        self.layout.prop(self, "end")

    def execute(self, ctx):
        try:
            if self.end and self.end <= self.start:
                raise ValueError("结束时间需要晚于起始")
            hud.clear_media()
            with store.edit() as d:
                store.note(getattr(self, "number", S.selected), d)["refs"][self.index].update(
                    start=self.start, end=self.end
                )
            redraw(ctx)
            return {"FINISHED"}
        except Exception as e:
            return fail(self, e)


def open_panel(ctx):
    area = ctx.area
    area.spaces.active.show_region_ui = True

    def choose():
        for a in bpy.context.screen.areas:
            if a == area:
                for r in a.regions:
                    if r.type == "UI":
                        try:
                            r.active_panel_category = "审阅"
                        except (AttributeError, TypeError, RuntimeError):
                            pass
                a.tag_redraw()

    bpy.app.timers.register(choose, first_interval=0.20)


class BRK_OT_action(Operator):
    bl_idname = "brk.action"
    bl_label = "审阅"
    cmd: StringProperty(options={"SKIP_SAVE"})
    number: IntProperty(options={"SKIP_SAVE"})
    value: StringProperty(options={"SKIP_SAVE"})
    tip: StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def description(cls, ctx, properties):
        return properties.tip or "审阅"

    def invoke(self, ctx, event):
        if self.cmd == "write":
            return ctx.window_manager.invoke_confirm(
                self,
                event,
                title="允许本机 Agent 修改并保存？",
                message="本次连接最多 1 小时。写入会一并保存当前未保存的手动修改。",
                confirm_text="开启写入",
            )
        if self.cmd == "detach":
            return ctx.window_manager.invoke_confirm(
                self,
                event,
                title="移除附件引用？",
                message="磁盘里的参考文件仍然保留。",
                confirm_text="移除",
            )
        return self.execute(ctx)

    def execute(self, ctx):
        op, i, val = self.cmd, self.number, self.value
        try:
            S.notice = ""
            if op == "toggle":
                S.enabled = not S.enabled
                if S.enabled:
                    open_panel(ctx)
                else:
                    stop_loop(ctx)
                    hud.clear_media()
                    bridge.stop()
            elif op == "pick":
                select(ctx, i)
            elif op == "loop":
                if S.loop:
                    stop_loop(ctx)
                else:
                    n = store.note(S.selected)
                    sc = ctx.scene
                    S.loop = (
                        sc.name,
                        sc.use_preview_range,
                        sc.frame_preview_start,
                        sc.frame_preview_end,
                    )
                    start, end = math.floor(n["start"]), math.ceil(n["end"])
                    if start == end:
                        start -= 6
                        end += 6
                    sc.use_preview_range = True
                    sc.frame_preview_start = start
                    sc.frame_preview_end = end
                    store.seek(sc, start)
                    if not ctx.screen.is_animation_playing:
                        bpy.ops.screen.animation_play()
            elif op == "zoom":
                S.zoom = not S.zoom
            elif op == "flip":
                S.left = not S.left
            elif op == "trails":
                S.trails = not S.trails
            elif op == "status":
                store.respond(S.selected, store.STATES[val], "human", val)
            elif op == "filter":
                S.filter = val
                S.page = 0
            elif op == "page":
                S.page = max(0, S.page + i)
            elif op == "undo":
                with store.edit() as d:
                    store.note(S.selected, d)["ink"].pop()
            elif op == "detach":
                hud.clear_media()
                with store.edit() as d:
                    store.note(S.selected, d)["refs"].pop(i)
            elif op == "preview":
                ref = store.note(S.selected)["refs"][i]
                if S.preview and S.preview["ref"]["path"] == ref["path"]:
                    hud.clear_media()
                else:
                    hud.open_media(ref)
            elif op in {"write", "read"}:
                bridge.start(op == "write")
            elif op == "stop":
                bridge.stop()
            elif op == "copy":
                ctx.window_manager.clipboard = bridge.active["session"]
            elif op == "export":
                from .api import export_bundle

                result = export_bundle()
                self.report({"INFO"}, "审阅包已保存到 " + str(result))
            redraw(ctx)
            return {"FINISHED"}
        except Exception as e:
            return fail(self, e)


class BRK_OT_track(Operator):
    bl_idname = "brk.track"
    bl_label = "时间段批注"
    bl_options = {"INTERNAL"}

    def invoke(self, ctx, event):
        x, y = event.mouse_region_x, event.mouse_region_y
        if not hud.in_bar(ctx, x, y) or S.stroke is not None:
            return {"PASS_THROUGH"}
        h = None if event.shift else hud.bar_hit(ctx, x, y)
        self.hit = h["id"] if h else 0
        self.x = x
        self.start = hud.frame_at(ctx, x)
        self.force = event.shift
        S.drag = (self.start, self.start)
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, ctx, event):
        ctx.area.tag_redraw()
        if event.type in {"ESC", "RIGHTMOUSE"} or not S.enabled:
            S.drag = None
            return {"CANCELLED"}
        end = hud.frame_at(ctx, event.mouse_region_x)
        if event.type == "MOUSEMOVE":
            S.drag = (self.start, end)
        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            S.drag = None
            if abs(event.mouse_region_x - self.x) < 4 and not self.force:
                if self.hit:
                    select(ctx, self.hit)
                else:
                    store.seek(ctx.scene, end)
            else:
                a, b = sorted([self.start, end])
                now = ctx.scene.frame_current + ctx.scene.frame_subframe
                f = now if a <= now <= b else self.start
                bpy.ops.brk.note("INVOKE_DEFAULT", ranged=True, start=a, end=b, focus=f)
            return {"FINISHED"}
        return {"RUNNING_MODAL"}


class BRK_OT_draw(Operator):
    bl_idname = "brk.draw"
    bl_label = "画面标注"
    bl_description = "左键拖动画一笔，可连续绘制。右键或 Esc 结束"
    kind: EnumProperty(items=[("pen", "画笔", ""), ("arrow", "箭头", ""), ("circle", "圈选", "")])

    def invoke(self, ctx, event):
        self.number = S.selected
        select(ctx, S.selected)
        self.region = next(r for r in ctx.area.regions if r.type == "WINDOW")
        self.rev = store.data()["rev"]
        ctx.window.cursor_modal_set("CROSSHAIR")
        ctx.area.header_text_set("审阅   /   左键拖动画一笔，松开保存    ·    右键或 Esc 结束")
        ctx.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def finish(self, ctx):
        S.stroke = None
        ctx.window.cursor_modal_restore()
        if ctx.area:
            ctx.area.header_text_set(None)
            ctx.area.tag_redraw()

    def cancel(self, ctx):
        self.finish(ctx)

    def modal(self, ctx, event):
        if event.type in {"ESC", "RIGHTMOUSE"} or not S.enabled:
            self.finish(ctx)
            return {"FINISHED"}
        try:
            r = self.region
            p = [(event.mouse_x - r.x) / r.width, (event.mouse_y - r.y) / r.height]
            if event.type == "LEFTMOUSE" and event.value == "PRESS" and min(p) >= 0 and max(p) <= 1:
                S.stroke = dict(kind=self.kind, points=[p])
            elif S.stroke and event.type == "MOUSEMOVE":
                pts = S.stroke["points"]
                if self.kind == "pen" and len(pts) < 4096:
                    pts.append(p)
                else:
                    pts[1:] = [p]
            elif S.stroke and event.type == "LEFTMOUSE" and event.value == "RELEASE":
                S.stroke["points"].append(p)
                with store.edit(self.rev) as d:
                    store.note(self.number, d)["ink"].append(S.stroke)
                self.rev = store.data()["rev"]
                S.stroke = None
            ctx.area.tag_redraw()
            return {"RUNNING_MODAL"}
        except Exception as e:
            self.finish(ctx)
            return fail(self, e)


def action(layout, cmd, label="", icon="NONE", number=0, val="", active=False, tip=""):
    op = layout.operator("brk.action", text=label, icon=icon, depress=active)
    op.cmd = cmd
    op.number = number
    op.value = val
    op.tip = tip or label
    return op


def header(self, ctx):
    action(
        self.layout,
        "toggle",
        "审阅",
        "GREASEPENCIL",
        active=S.enabled,
        tip="开启或退出动画审阅模式",
    )


def detail(layout, n):
    card = layout.box()
    row = card.row(align=True)
    action(
        row,
        "pick",
        f"#{n['id']}   {times(n)}",
        "VIEW_CAMERA",
        n["id"],
        tip="回到重点帧和记录的视角",
    )
    row.operator("brk.note", text="", icon="GREASEPENCIL").number = n["id"]
    if n["target"]:
        card.label(text="  /  ".join(x for x in (n["target"], n.get("bone")) if x), icon="PINNED")
    card.label_multiline(text=n["text"], max_lines=18)
    row = card.row(align=True)
    action(
        row,
        "loop",
        "停止循环" if S.loop else "循环",
        "PAUSE" if S.loop else "PLAY",
        active=bool(S.loop),
    )
    action(row, "zoom", "整片" if S.zoom else "局部", "VIEWZOOM", active=S.zoom)
    row = card.row(align=True)
    for k, t in [("pen", "画笔"), ("arrow", "箭头"), ("circle", "圈选")]:
        row.operator("brk.draw", text=t).kind = k
    if n["ink"]:
        action(row, "undo", icon="LOOP_BACK", tip="撤掉这条批注最后一笔")
    for i, ref in enumerate(n["refs"]):
        row = card.row(align=True)
        playing = S.preview and S.preview["ref"]["path"] == ref["path"]
        action(
            row,
            "preview",
            ref["name"],
            "FILE_MOVIE" if ref["video"] else "FILE_IMAGE",
            i,
            active=bool(playing),
            tip="显示或关闭参考画中画",
        )
        if playing:
            action(row, "flip", icon="ARROW_LEFTRIGHT", tip="切换参考画面左右位置")
        if ref["video"]:
            row.operator("brk.trim", text="", icon="TIME").index = i
        action(row, "detach", icon="X", number=i, tip="移除引用")
        if ref["video"]:
            stop = f"{ref['end']:g}s" if ref["end"] else "片尾"
            card.label(text=f"  {ref['start']:g}s – {stop}")
    if S.preview and S.preview["error"]:
        card.label_multiline(text=S.preview["error"], icon="INFO")
    card.operator("brk.attach", text="添加图片 / 视频", icon="FILEBROWSER")
    if n.get("trail"):
        action(
            card,
            "trails",
            "前后轨迹对照",
            "CURVE_BEZCIRCLE",
            active=S.trails,
            tip="橙色为修改前，蓝色为修改后。显示提交时物体原点或骨骼尾端的位置",
        )
    if n["replies"]:
        card.separator()
    for reply in n["replies"]:
        who = "Agent" if reply["author"] == "agent" else "审阅者"
        card.label_multiline(text=who + "  ·  " + reply["text"], max_lines=12)
    row = card.row(align=True)
    row.operator("brk.reply", text="回复")
    if n["status"] == "open":
        action(row, "status", "送复核", val="review")
    if n["status"] != "done":
        action(row, "status", "通过", "CHECKMARK", val="done")
    if n["status"] != "open":
        action(row, "status", "重开", val="open")


class BRK_PT_panel(Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "审阅"
    bl_label = "动画审阅"

    def draw(self, ctx):
        layout = self.layout
        if not S.enabled:
            row = layout.row()
            row.scale_y = 1.4
            action(row, "toggle", "开启审阅", "GREASEPENCIL")
            return
        try:
            d = store.data()
        except Exception as exc:
            layout.label_multiline(text=str(exc), icon="INFO")
            return
        row = layout.row(align=True)
        row.scale_y = 1.35
        row.operator("brk.note", text="批注此帧", icon="ADD")
        action(row, "toggle", "退出")
        layout.label(text="在视口下方拖选时间段", icon="TIME")
        if not bpy.data.filepath:
            layout.label_multiline(text="新工程请先保存，批注才能自动写入磁盘", icon="INFO")
        if S.notice or bridge.warning:
            layout.label_multiline(text=S.notice or bridge.warning, icon="INFO")
        notes = sorted(hud.visible(ctx), key=lambda n: (n["start"], n["id"]))
        n = hud.selected()
        row = layout.row(align=True)
        for val, label in {"all": "全部", **store.STATES}.items():
            action(row, "filter", label, val=val, active=S.filter == val)
        if not notes:
            layout.label(text="本场景暂无匹配的批注")
        page = min(S.page, max(0, (len(notes) - 1) // 5))
        for note in notes[page * 5 : page * 5 + 5]:
            icon = {"open": "RADIOBUT_ON", "review": "TIME", "done": "CHECKMARK"}[note["status"]]
            text = f"#{note['id']}  {times(note)}   {note['text'].splitlines()[0]}"
            action(layout, "pick", text, icon, note["id"], active=n is note, tip=note["text"][:180])
        if len(notes) > 5:
            row = layout.row(align=True)
            if page > 0:
                action(row, "page", icon="TRIA_LEFT", number=-1, tip="上一页")
            row.label(text=f"{page + 1} / {(len(notes) + 4) // 5}")
            if (page + 1) * 5 < len(notes):
                action(row, "page", icon="TRIA_RIGHT", number=1, tip="下一页")
        if n and n["scene"] == ctx.scene.name:
            detail(layout, n)
        if bpy.data.filepath and d["rev"]:
            row = layout.row()
            action(
                row,
                "export",
                icon="EXPORT",
                tip="在工程旁生成 ZIP，含 .blend 和审阅附件，不含外链模型或贴图",
            )
            row.label(text=f"本地已记录   ·   修订 {d['rev']}", icon="CHECKMARK")
        row = layout.row(align=True)
        if bridge.active:
            action(
                row,
                "copy",
                "Agent  ·  " + ("可写" if bridge.active["write"] else "只读"),
                "LINKED",
                tip="复制会话 ID",
            )
            action(row, "stop", "断开")
        else:
            action(
                row, "read", "只读连接", "UNLINKED", tip="允许本机 Agent 读取批注和场景，1 小时有效"
            )
            action(
                row,
                "write",
                "Agent 编辑",
                "PLUGIN",
                tip="允许本机 Agent 提交关键帧和保存，1 小时有效",
            )


classes = (
    BRK_OT_note,
    BRK_OT_reply,
    BRK_OT_attach,
    BRK_OT_trim,
    BRK_OT_action,
    BRK_OT_track,
    BRK_OT_draw,
    BRK_PT_panel,
)


def register():
    global _handle
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_HT_header.append(header)
    if not bpy.app.background:
        _handle = bpy.types.SpaceView3D.draw_handler_add(hud.draw, (), "WINDOW", "POST_PIXEL")
        cfg = bpy.context.window_manager.keyconfigs.addon
        if cfg:
            km = cfg.keymaps.new(name="3D View", space_type="VIEW_3D")
            for shift in (False, True):
                key = km.keymap_items.new("brk.track", "LEFTMOUSE", "PRESS", shift=shift, head=True)
                _keymaps.append((km, key))


def unregister():
    global _handle
    if not bpy.app.background:
        hud.clear_media()
        stop_loop(bpy.context)
    if _handle:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
        _handle = None
    for km, key in _keymaps:
        km.keymap_items.remove(key)
    _keymaps.clear()
    bpy.types.VIEW3D_HT_header.remove(header)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
