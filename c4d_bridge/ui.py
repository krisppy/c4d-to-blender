"""N-Panel fallback UI and Cinema Slate card host for C4D to Blender."""

import bpy

from . import cinema_ui


class C4DBRIDGE_OT_SwitchToCard(bpy.types.Operator):
    bl_idname = "c4d_bridge.switch_to_card"
    bl_label = "Cinema Card UI"
    bl_description = "Switch to the Cinema Slate floating viewport card interface"

    def execute(self, context):
        prefs = cinema_ui._get_prefs(context)
        if prefs is not None:
            prefs.ui_style = "CARD"
        cinema_ui._STATE["failed"] = None
        if cinema_ui._STATE.get("handle") is None:
            cinema_ui.register_card()
        cinema_ui._tag_redraw_all()
        return {"FINISHED"}


class C4DBRIDGE_PT_CardHostPanel(bpy.types.Panel):
    """Transparent tab host active only while the Cinema Slate floating card is on."""

    bl_idname = "C4DBRIDGE_PT_CardHostPanel"
    bl_label = "C4D"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "C4D"
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context):
        return cinema_ui.is_card_active(context)

    def draw(self, context):
        cinema_ui.note_panel_drawn(context)


class C4DBRIDGE_PT_MainPanel(bpy.types.Panel):
    bl_label = "C4D to Blender (v1.0.0)"
    bl_idname = "C4DBRIDGE_PT_MainPanel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "C4D"

    @classmethod
    def poll(cls, context):
        return not cinema_ui.is_card_active(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        wm = context.window_manager

        layout.operator("c4d_bridge.switch_to_card", text="Switch to Cinema Card", icon="WINDOW")

        if cinema_ui._STATE.get("failed"):
            err_box = layout.box()
            err_box.label(text="Cinema Card fallback active:", icon="ERROR")
            err_box.label(text=str(cinema_ui._STATE["failed"])[:64])

        # Listener & Ping row
        box = layout.box()
        row = box.row(align=True)
        is_running = bool(wm.c4d_listening)
        status_icon = "RADIOBUT_ON" if is_running else "RADIOBUT_OFF"
        status_label = f"Listening :{scene.c4d_port}" if is_running else "Offline"
        row.label(text=status_label, icon=status_icon)
        row.operator(
            "c4d_bridge.toggle_listener",
            text="Stop" if is_running else "Start",
            icon="PAUSE" if is_running else "PLAY",
            depress=is_running,
        )
        row.operator("c4d_bridge.ping_c4d", text="", icon="PLUGIN")

        if wm.c4d_status_msg:
            sub = box.row()
            sub.scale_y = 0.85
            sub.label(text=wm.c4d_status_msg, icon="INFO")

        # Push to C4D primary button
        push_row = layout.row(align=True)
        push_row.scale_y = 1.3
        push_row.operator("c4d_bridge.push_to_c4d", text="Push Selected to C4D", icon="EXPORT")

        # Transfer & Sync options
        col = layout.column(align=True)
        fmt_row = col.row(align=True)
        fmt_row.prop(scene, "c4d_push_format", expand=True)
        col.prop(scene, "c4d_push_animated", text="Push Animated Range", toggle=True)

        col.separator(factor=0.5)
        scale_split = col.split(factor=0.52, align=True)
        scale_split.prop(scene, "c4d_auto_scale", text="Auto (cm <-> m)", toggle=True)
        sub_scale = scale_split.row(align=True)
        sub_scale.enabled = not scene.c4d_auto_scale
        sub_scale.prop(scene, "c4d_custom_scale", text="Scale")

        col.prop(scene, "c4d_sync_timeline", text="Sync Scene FPS & Frame Range")
        col.prop(scene, "c4d_update_in_place", text="Update in Place (Keep Materials)")

        # Port configuration
        port_row = layout.row(align=True)
        port_row.enabled = not is_running
        port_row.prop(scene, "c4d_port", text="Blender")
        port_row.prop(scene, "c4d_remote_port", text="C4D")

        # Last import controls
        if wm.c4d_last_filepath:
            imp_box = layout.box()
            imp_box.label(text=f"Last: {wm.c4d_last_scene} ({wm.c4d_last_time})", icon="FILE_CACHE")
            btn_row = imp_box.row(align=True)
            btn_row.operator("c4d_bridge.reload_last", text="Reload", icon="FILE_REFRESH")
            btn_row.operator("c4d_bridge.reimport_last", text="Re-import (Keep Mats)", icon="IMPORT")


CLASSES = (
    C4DBRIDGE_OT_SwitchToCard,
    C4DBRIDGE_PT_CardHostPanel,
    C4DBRIDGE_PT_MainPanel,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
