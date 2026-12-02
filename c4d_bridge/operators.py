"""Operators and background queue polling for C4D to Blender."""

import json
import os
import queue

import bpy

from . import exporter, importer, server

_SERVER = None
_TIMER_ACTIVE = False
_LAST_PAYLOAD = None


def _blender_version_str():
    return ".".join(str(x) for x in bpy.app.version)


def is_listening():
    return _SERVER is not None and _SERVER.is_running


def _poll_queue_timer():
    """Main-thread bpy.app.timers callback draining incoming C4D bridge jobs."""
    global _TIMER_ACTIVE, _LAST_PAYLOAD

    if _SERVER is None or not _SERVER.is_running:
        _TIMER_ACTIVE = False
        return None

    wm = bpy.context.window_manager
    scene = bpy.context.scene
    processed = False

    while True:
        try:
            payload = _SERVER.incoming_queue.get_nowait()
        except queue.Empty:
            break

        _LAST_PAYLOAD = payload
        ok, msg, _count = importer.handle_import(payload, scene=scene, force_reimport=False)
        wm.c4d_status_msg = msg
        wm.c4d_last_filepath = str(payload.get("filepath") or "")
        wm.c4d_last_scene = str(payload.get("scene_name") or "scene")
        wm.c4d_last_time = importer.format_timestamp()
        wm.c4d_last_payload_json = json.dumps(payload)
        processed = True
        print(f"[C4D to Blender] {'OK' if ok else 'ERR'}: {msg}")

    if processed:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()

    return 0.15


def start_listener(context):
    global _SERVER, _TIMER_ACTIVE

    wm = context.window_manager
    scene = context.scene
    port = int(scene.c4d_port)

    if _SERVER is not None and _SERVER.is_running:
        wm.c4d_listening = True
        return True, f"Listening on {server.DEFAULT_HOST}:{port}"

    _SERVER = server.C4DBridgeTCPServer(
        host=server.DEFAULT_HOST,
        port=port,
        blender_version=_blender_version_str(),
    )
    ok, msg = _SERVER.start()
    wm.c4d_listening = ok
    wm.c4d_status_msg = msg

    if ok and not _TIMER_ACTIVE:
        _TIMER_ACTIVE = True
        bpy.app.timers.register(_poll_queue_timer, first_interval=0.15, persistent=True)

    return ok, msg


def stop_listener(context=None):
    global _SERVER, _TIMER_ACTIVE

    if _SERVER is not None:
        _SERVER.stop()
        _SERVER = None
    _TIMER_ACTIVE = False

    if context is not None and hasattr(context, "window_manager") and context.window_manager is not None:
        context.window_manager.c4d_listening = False
        context.window_manager.c4d_status_msg = "Listener stopped"


def _get_last_payload(context):
    if _LAST_PAYLOAD:
        return _LAST_PAYLOAD
    wm = context.window_manager
    raw = getattr(wm, "c4d_last_payload_json", "")
    if raw:
        try:
            return json.loads(raw)
        except Exception:
            pass
    fp = getattr(wm, "c4d_last_filepath", "")
    if fp:
        return {"action": "import", "filepath": fp, "scene_name": wm.c4d_last_scene}
    return None


class C4DBRIDGE_OT_ToggleListener(bpy.types.Operator):
    bl_idname = "c4d_bridge.toggle_listener"
    bl_label = "Start / Stop Listener"
    bl_description = "Start or stop listening on localhost TCP for Cinema 4D exports"

    def execute(self, context):
        if is_listening():
            stop_listener(context)
            self.report({"INFO"}, "C4D to Blender listener stopped")
        else:
            ok, msg = start_listener(context)
            self.report({"INFO"} if ok else {"ERROR"}, msg)
        return {"FINISHED"}


class C4DBRIDGE_OT_PingC4D(bpy.types.Operator):
    bl_idname = "c4d_bridge.ping_c4d"
    bl_label = "Ping C4D"
    bl_description = "Check if Cinema 4D's C4D to Blender listener is online"

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager
        ok, msg = server.ping_c4d(port=int(scene.c4d_remote_port))
        wm.c4d_remote_online = ok
        wm.c4d_status_msg = msg
        self.report({"INFO"} if ok else {"WARNING"}, msg)
        return {"FINISHED"}


class C4DBRIDGE_OT_PushToC4D(bpy.types.Operator):
    bl_idname = "c4d_bridge.push_to_c4d"
    bl_label = "Push to C4D"
    bl_description = "Export selected Blender objects and send them to Cinema 4D"

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager

        if getattr(scene, "c4d_auto_scale", True):
            push_scale = 100.0 if scene.c4d_push_format == "ABC" else 1.0
        else:
            custom = float(getattr(scene, "c4d_custom_scale", 0.01))
            push_scale = (1.0 / custom) if custom > 1e-6 else 100.0

        fmt = "usdc" if scene.c4d_push_format == "USD" else "abc"
        ok, msg, payload = exporter.export_selected_for_c4d(
            context,
            fmt=fmt,
            animated=bool(scene.c4d_push_animated),
            scale_factor=push_scale,
        )
        if not ok or payload is None:
            wm.c4d_status_msg = msg
            self.report({"ERROR"}, msg)
            return {"CANCELLED"}

        sent_ok, _resp, tcp_msg = server.send_to_c4d(
            payload,
            port=int(scene.c4d_remote_port),
        )
        wm.c4d_remote_online = sent_ok
        wm.c4d_last_time = importer.format_timestamp()
        if sent_ok:
            status = f"Pushed {os.path.basename(payload['filepath'])} to C4D"
            wm.c4d_status_msg = status
            self.report({"INFO"}, status)
        else:
            status = f"Exported ({tcp_msg})"
            wm.c4d_status_msg = status
            self.report({"WARNING"}, f"{status}: {payload['filepath']}")
        return {"FINISHED"}


class C4DBRIDGE_OT_ReloadLast(bpy.types.Operator):
    bl_idname = "c4d_bridge.reload_last"
    bl_label = "Reload Last Import"
    bl_description = "Reload the last Cinema 4D Alembic/USD export in place (keeping materials)"

    def execute(self, context):
        payload = _get_last_payload(context)
        if not payload:
            self.report({"WARNING"}, "No previous C4D import found")
            return {"CANCELLED"}
        ok, msg, _count = importer.handle_import(payload, scene=context.scene, force_reimport=False)
        context.window_manager.c4d_status_msg = msg
        context.window_manager.c4d_last_time = importer.format_timestamp()
        self.report({"INFO"} if ok else {"ERROR"}, msg)
        return {"FINISHED"}


class C4DBRIDGE_OT_ReimportLast(bpy.types.Operator):
    bl_idname = "c4d_bridge.reimport_last"
    bl_label = "Re-import (Keep Mats)"
    bl_description = "Replace C4D_Import collection and automatically rematch Blender materials"

    def execute(self, context):
        payload = _get_last_payload(context)
        if not payload:
            self.report({"WARNING"}, "No previous C4D import found")
            return {"CANCELLED"}
        ok, msg, _count = importer.handle_import(payload, scene=context.scene, force_reimport=True)
        context.window_manager.c4d_status_msg = msg
        context.window_manager.c4d_last_time = importer.format_timestamp()
        self.report({"INFO"} if ok else {"ERROR"}, msg)
        return {"FINISHED"}


CLASSES = (
    C4DBRIDGE_OT_ToggleListener,
    C4DBRIDGE_OT_PingC4D,
    C4DBRIDGE_OT_PushToC4D,
    C4DBRIDGE_OT_ReloadLast,
    C4DBRIDGE_OT_ReimportLast,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
