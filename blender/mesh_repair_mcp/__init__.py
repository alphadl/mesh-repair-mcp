# SPDX-FileCopyrightText: 2026 Agentic Mesh Repair contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# This extension is free software. You can redistribute it and/or modify it
# under the GNU General Public License as published by the Free Software
# Foundation, either version 3 of the License, or any later version.
# It comes without any warranty, including merchantability or fitness for
# a particular purpose. See the accompanying LICENSE for details.

"""Offline Blender extension. No subprocesses, network calls or file writes."""

import json

import bpy

from .geometry import blocker, inspect_mesh, repair_copy


def _zh(context):
    return context.window_manager.mesh_repair_mcp_zh


def _remember(context, source, before, copy=None, after=None):
    context.window_manager.mesh_repair_mcp_snapshot = json.dumps({
        "source": source.name,
        "before": before,
        "candidate": copy.name if copy else None,
        "after": after,
        "blocker": blocker(source),
    }, ensure_ascii=False)


class MESHREPAIRMCP_OT_inspect(bpy.types.Operator):
    bl_idname = "mesh_repair_mcp.inspect"
    bl_label = "Inspect Base Mesh"
    bl_description = "Count local topology issues without applying modifiers or changing geometry"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH' and obj.mode == 'OBJECT'

    def execute(self, context):
        obj = context.active_object
        try:
            stats, _ = inspect_mesh(obj)
            _remember(context, obj, stats)
        except (RuntimeError, ValueError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class MESHREPAIRMCP_OT_winding(bpy.types.Operator):
    bl_idname = "mesh_repair_mcp.winding_copy"
    bl_label = "Fix Winding on a Copy"
    bl_description = "Recheck the active mesh and create a hidden, render-disabled review copy"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return MESHREPAIRMCP_OT_inspect.poll(context)

    def execute(self, context):
        obj = context.active_object
        try:
            candidate, before, after = repair_copy(context, obj)
        except (RuntimeError, ValueError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        _remember(context, obj, before, candidate, after)
        self.report({'INFO'}, ("已创建隐藏副本 " if _zh(context) else "Hidden copy: ") + candidate.name)
        return {'FINISHED'}


class MESHREPAIRMCP_OT_copy_stats(bpy.types.Operator):
    bl_idname = "mesh_repair_mcp.copy_stats"
    bl_label = "Copy Check Results"
    bl_description = "Copy last counts as JSON, excluding object names, coordinates and file paths"

    def execute(self, context):
        manager = context.window_manager
        if not manager.mesh_repair_mcp_snapshot:
            return {'CANCELLED'}
        data = json.loads(manager.mesh_repair_mcp_snapshot)
        manager.clipboard = json.dumps({
            "blender": bpy.app.version_string, "space": "object_local",
            "before": data["before"], "after": data["after"], "blocker": data["blocker"],
        }, indent=2)
        self.report({'INFO'}, "已复制检查结果" if _zh(context) else "Copied check results")
        return {'FINISHED'}


class MESHREPAIRMCP_PT_panel(bpy.types.Panel):
    bl_label = "Mesh Repair MCP"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Mesh Repair"

    def draw(self, context):
        layout = self.layout
        manager = context.window_manager
        zh = _zh(context)

        def tr(en, cn):
            return cn if zh else en

        layout.prop(manager, "mesh_repair_mcp_zh", text="中文", toggle=True)
        if not MESHREPAIRMCP_OT_inspect.poll(context):
            layout.label(text=tr("Select a mesh in Object Mode", "请在物体模式选择网格"))
            return
        layout.label(text=tr("Base mesh · local space", "基础网格 · 局部坐标"))
        layout.operator("mesh_repair_mcp.inspect", text=tr("Inspect", "检查网格"), icon='VIEWZOOM')
        layout.operator("mesh_repair_mcp.winding_copy",
                        text=tr("Fix Winding on Copy", "在副本上修复面朝向"), icon='DUPLICATE')
        if not manager.mesh_repair_mcp_snapshot:
            return
        result = json.loads(manager.mesh_repair_mcp_snapshot)
        box = layout.box()
        box.label(text=tr("Last check · ", "上次检查 · ") + result["source"])
        before, after = result["before"], result["after"]
        for key, en, cn in (
            ("vertices", "Vertices", "顶点"), ("faces", "Faces", "面"),
            ("shells", "Face components", "连通面组"),
            ("boundary", "Boundary edges", "边界边"),
            ("wire", "Wire edges", "孤立边"),
            ("overused", "Edges with 3+ faces", "连接三个及以上面的边"),
            ("nonmanifold_vertices", "Blender non-manifold", "Blender 非流形顶点"),
            ("duplicates", "Repeated face sets", "重复顶点集的面"),
            ("degenerate", "Zero-area faces", "零面积面"),
            ("winding_conflicts", "Winding conflicts", "朝向冲突边"),
            ("flips", "Faces to flip", "需翻转的面"),
        ):
            row = box.row()
            row.label(text=tr(en, cn))
            value = str(before.get(key, "–"))
            if after:
                value += " → " + str(after.get(key, "–"))
            row.label(text=value)
        # Keep these separate from the before/after winding counts above.
        box.label(text=tr("Vertex links · source", "顶点邻域 · 原件"))
        for key, en, cn in (
            ("indexed", "Non-manifold · ID", "非流形顶点 · 原索引"),
            ("positions", "Non-manifold · XYZ", "非流形顶点 · 同坐标"),
            ("introduced_nonmanifold_vertices", "New at equal XYZ", "同坐标分组新增"),
        ):
            value = before.get(key)
            if isinstance(value, dict):
                value = value["nonmanifold_vertices"]
            row = box.row()
            row.label(text=tr(en, cn))
            row.label(text=tr("Unknown", "未完成") if value is None else str(value))
        if result["candidate"]:
            box.label(text=result["candidate"], icon='HIDE_ON')
            box.label(text=tr("Unhide in Outliner to review", "在大纲视图显示副本后复核"))
        elif result["blocker"]:
            box.label(text=result["blocker"], icon='INFO')
        elif "flips" not in before:
            box.label(text=tr("Manual review required", "需要人工复核"))
        box.label(text=tr("Self-intersections unchecked", "未检查自相交"), icon='INFO')
        box.operator("mesh_repair_mcp.copy_stats",
                     text=tr("Copy Counts as JSON", "复制计数为 JSON"), icon='COPYDOWN')


_CLASSES = (MESHREPAIRMCP_OT_inspect, MESHREPAIRMCP_OT_winding,
            MESHREPAIRMCP_OT_copy_stats, MESHREPAIRMCP_PT_panel)


def register():
    wm = bpy.types.WindowManager
    wm.mesh_repair_mcp_snapshot = bpy.props.StringProperty(options={'SKIP_SAVE'})
    wm.mesh_repair_mcp_zh = bpy.props.BoolProperty(
        default=(bpy.app.translations.locale or '').startswith("zh"), options={'SKIP_SAVE'})
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
    del bpy.types.WindowManager.mesh_repair_mcp_zh
    del bpy.types.WindowManager.mesh_repair_mcp_snapshot
