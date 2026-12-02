"""C4D to Blender — Lightweight Two-Way Cinema 4D <-> Blender Bridge Plugin.

Installation:
  Add the `c4d_bridge_c4d` folder to Cinema 4D's Plugin Search Paths:
  Edit -> Preferences -> Plugins -> Search Paths -> Add Folder...
  Restart Cinema 4D and open via Extensions -> C4D to Blender.
"""

import importlib
import os
import sys

_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)

import c4d  # type: ignore

_SUBMODULES = (
    "c4d_bridge_pkg",
    "c4d_bridge_pkg.protocol",
    "c4d_bridge_pkg.bridge_sender",
    "c4d_bridge_pkg.bridge_receiver",
    "c4d_bridge_pkg.ui_dialog",
)


def _reload_modules():
    """Reload already-imported submodules when C4D runs Reload Python Plugins."""
    reloaded = []
    for mod_name in _SUBMODULES:
        mod = sys.modules.get(mod_name)
        if mod is not None:
            importlib.reload(mod)
            reloaded.append(mod_name)
    if reloaded:
        print(f"[C4D to Blender] Reloaded {len(reloaded)} module(s)")


_reload_modules()

from c4d_bridge_pkg import PLUGIN_ID, __version__
from c4d_bridge_pkg.ui_dialog import C4DBridgeDialog

_CMD_INSTANCE = None


class C4DBridgeCommand(c4d.plugins.CommandData):
    """CommandData entry point exposing C4D to Blender under Extensions."""

    def __init__(self):
        super().__init__()
        self._dialog = None

    def _get_dialog(self):
        if self._dialog is None:
            self._dialog = C4DBridgeDialog()
        return self._dialog

    def close_dialog(self):
        if self._dialog is not None:
            try:
                if self._dialog.IsOpen():
                    self._dialog.Close()
            except Exception:
                pass
            self._dialog = None

    def Execute(self, doc):
        dlg = self._get_dialog()
        return dlg.Open(
            dlgtype=c4d.DLG_TYPE_ASYNC,
            pluginid=PLUGIN_ID,
            defaultw=360,
            defaulth=360,
        )

    def RestoreLayout(self, sec_ref):
        dlg = self._get_dialog()
        return dlg.Restore(pluginid=PLUGIN_ID, secret=sec_ref)


def PluginMessage(msg_id, data):
    """Auto-close open dialog when C4D runs Reload Python Plugins."""
    reload_id = getattr(c4d, "C4DPL_RELOADPYTHONPLUGINS", None)
    if reload_id is not None and msg_id == reload_id:
        if _CMD_INSTANCE is not None:
            _CMD_INSTANCE.close_dialog()
        return True
    return False


def register_c4d_bridge():
    """Register C4D to Blender CommandData plugin with Cinema 4D."""
    global _CMD_INSTANCE
    _CMD_INSTANCE = C4DBridgeCommand()
    ok = c4d.plugins.RegisterCommandPlugin(
        id=PLUGIN_ID,
        str="C4D to Blender",
        info=0,
        icon=None,
        help=f"C4D to Blender v{__version__} — Two-Way Cinema 4D <-> Blender Bridge",
        dat=_CMD_INSTANCE,
    )
    if ok:
        print(f"[C4D to Blender] Registered v{__version__} (Plugin ID {PLUGIN_ID})")
    else:
        print(f"[C4D to Blender] Plugin already registered or failed (ID {PLUGIN_ID})")
    return ok


if __name__ == "__main__":
    register_c4d_bridge()
