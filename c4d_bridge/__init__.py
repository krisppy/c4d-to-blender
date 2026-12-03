"""C4D to Blender — Two-Way Cinema 4D <-> Blender Bridge (Blender 4.2-5.3+)."""

bl_info = {
    "name": "C4D to Blender",
    "author": "Kris Pruekvimolphan",
    "version": (1, 0, 1),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > C4D",
    "description": "Two-way Cinema 4D <-> Blender bridge over localhost TCP with Cinema Slate UI, in-place Alembic reload, and material preservation",
    "category": "Import-Export",
}

import importlib
import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

if "cinema_ui" in locals():
    importlib.reload(server)
    importlib.reload(importer)
    importlib.reload(exporter)
    importlib.reload(preferences)
    importlib.reload(operators)
    importlib.reload(updater)
    importlib.reload(cinema_ui)
    importlib.reload(ui)
else:
    from . import cinema_ui, exporter, importer, operators, preferences, server, ui, updater


SCENE_PROPS = {
    "c4d_port": IntProperty(
        name="Blender Port",
        default=server.DEFAULT_BLENDER_PORT,
        min=1024,
        max=65535,
        description="Localhost TCP port where Blender listens for Cinema 4D exports",
    ),
    "c4d_remote_port": IntProperty(
        name="C4D Port",
        default=server.DEFAULT_C4D_PORT,
        min=1024,
        max=65535,
        description="Localhost TCP port where Cinema 4D listens for Blender pushes",
    ),
    "c4d_push_format": EnumProperty(
        name="Push Format",
        description="File format used when pushing selected Blender objects to Cinema 4D",
        items=[
            ("ABC", "Alembic", "Export as Alembic (.abc)"),
            ("USD", "USD", "Export as binary USD (.usdc)"),
        ],
        default="ABC",
    ),
    "c4d_push_animated": BoolProperty(
        name="Push Animated Range",
        default=False,
        description="Export full scene frame range instead of only the current frame when pushing to C4D",
    ),
    "c4d_auto_scale": BoolProperty(
        name="Auto Scale (cm <-> m)",
        default=True,
        description="Automatically convert between Blender meters and Cinema 4D centimeters",
    ),
    "c4d_custom_scale": FloatProperty(
        name="Custom Scale",
        default=0.01,
        min=0.0001,
        max=100.0,
        precision=4,
        description="Custom import scale when Auto Scale is disabled",
    ),
    "c4d_sync_timeline": BoolProperty(
        name="Sync Scene FPS & Frame Range",
        default=True,
        description="Match scene FPS and start/end frames between Blender and Cinema 4D",
    ),
    "c4d_update_in_place": BoolProperty(
        name="Update in Place (Keep Materials)",
        default=True,
        description="Reload existing Alembic CacheFiles in place and rematch Blender materials",
    ),
}

WM_PROPS = {
    "c4d_listening": BoolProperty(default=False),
    "c4d_remote_online": BoolProperty(default=False),
    "c4d_status_msg": StringProperty(default=""),
    "c4d_last_filepath": StringProperty(default=""),
    "c4d_last_scene": StringProperty(default=""),
    "c4d_last_time": StringProperty(default=""),
    "c4d_last_payload_json": StringProperty(default=""),
}


def _auto_check_enabled() -> bool:
    try:
        addon = bpy.context.preferences.addons.get(__package__)
        return bool(addon and addon.preferences.auto_check_updates)
    except Exception:
        return True


def register():
    for name, prop in SCENE_PROPS.items():
        setattr(bpy.types.Scene, name, prop)
    for name, prop in WM_PROPS.items():
        setattr(bpy.types.WindowManager, name, prop)

    preferences.register()
    operators.register()
    cinema_ui.register()
    ui.register()

    updater.schedule_startup_check(_auto_check_enabled)


def unregister():
    operators.stop_listener(bpy.context if hasattr(bpy, "context") else None)
    ui.unregister()
    cinema_ui.unregister()
    operators.unregister()
    preferences.unregister()

    for name in WM_PROPS:
        if hasattr(bpy.types.WindowManager, name):
            delattr(bpy.types.WindowManager, name)
    for name in SCENE_PROPS:
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
