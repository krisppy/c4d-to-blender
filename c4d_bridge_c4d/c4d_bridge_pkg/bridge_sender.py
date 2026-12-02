"""Cinema 4D -> Blender Bridge sender (Alembic .abc / USD .usdc + localhost TCP)."""

import os
import re
import tempfile
import time

from .protocol import DEFAULT_BLENDER_PORT, DEFAULT_HOST, send_tcp_message

_FORMAT_ABCEXPORT_FALLBACK = 1028082
_FORMAT_USDEXPORT_FALLBACK = 1055179


def _sanitize_name(name):
    """Turn a C4D document name into a safe filename stem."""
    stem = os.path.splitext(str(name or "c4d_scene"))[0]
    cleaned = re.sub(r"[^A-Za-z0-9_\-]+", "_", stem).strip("_")
    return cleaned or "c4d_scene"


def _resolve_frame_range(doc, range_mode):
    """Return (fps, start_frame, end_frame, is_animated) from the active C4D document."""
    fps = int(doc.GetFps()) if hasattr(doc, "GetFps") else 24
    cur = int(doc.GetTime().GetFrame(fps)) if hasattr(doc, "GetTime") else 0
    if range_mode == "current":
        return fps, cur, cur, False
    if range_mode == "timeline":
        start = int(doc.GetMinTime().GetFrame(fps)) if hasattr(doc, "GetMinTime") else 0
        end = int(doc.GetMaxTime().GetFrame(fps)) if hasattr(doc, "GetMaxTime") else 90
        return fps, start, end, (end > start)
    start = int(doc.GetLoopMinTime().GetFrame(fps)) if hasattr(doc, "GetLoopMinTime") else 0
    end = int(doc.GetLoopMaxTime().GetFrame(fps)) if hasattr(doc, "GetLoopMaxTime") else 90
    return fps, start, end, (end > start)


def _configure_alembic_exporter(c4d_mod, scope, start_frame, end_frame):
    """Configure C4D's native Alembic exporter BaseContainer defensively."""
    fmt_id = getattr(c4d_mod, "FORMAT_ABCEXPORT", _FORMAT_ABCEXPORT_FALLBACK)
    plug = c4d_mod.plugins.FindPlugin(fmt_id, c4d_mod.PLUGINTYPE_SCENESAVER)
    if plug is None:
        return fmt_id

    data = {}
    if not plug.Message(c4d_mod.MSG_RETRIEVEPRIVATEDATA, data):
        return fmt_id

    imexporter = data.get("imexporter")
    if imexporter is None:
        return fmt_id

    def _set_if_exists(const_name, value):
        pid = getattr(c4d_mod, const_name, None)
        if pid is not None:
            try:
                imexporter[pid] = value
            except Exception:
                pass

    _set_if_exists("ABCEXPORT_FRAME_START", start_frame)
    _set_if_exists("ABCEXPORT_FRAME_END", end_frame)
    _set_if_exists("ABCEXPORT_FRAME_STEP", 1)
    _set_if_exists("ABCEXPORT_SUBFRAMES", 1)
    _set_if_exists("ABCEXPORT_SELECTION_ONLY", scope == "selected")
    _set_if_exists("ABCEXPORT_CAMERAS", True)
    _set_if_exists("ABCEXPORT_SPLINES", True)
    _set_if_exists("ABCEXPORT_UVS", True)
    _set_if_exists("ABCEXPORT_NORMALS", True)
    _set_if_exists("ABCEXPORT_VERTEX_COLORS", True)
    _set_if_exists("ABCEXPORT_DISPLAY_COLORS", True)
    _set_if_exists("ABCEXPORT_VERTEX_MAPS", True)
    _set_if_exists("ABCEXPORT_VISIBILITY", True)
    _set_if_exists("ABCEXPORT_POLYGONSELECTIONS", True)
    _set_if_exists("ABCEXPORT_HAIR", False)
    _set_if_exists("ABCEXPORT_GLOBAL_MATRIX", False)
    return fmt_id


def _configure_usd_exporter(c4d_mod, scope):
    """Configure C4D's native USD exporter BaseContainer defensively."""
    fmt_id = getattr(c4d_mod, "FORMAT_USDEXPORT", _FORMAT_USDEXPORT_FALLBACK)
    plug = c4d_mod.plugins.FindPlugin(fmt_id, c4d_mod.PLUGINTYPE_SCENESAVER)
    if plug is None:
        return fmt_id

    data = {}
    if not plug.Message(c4d_mod.MSG_RETRIEVEPRIVATEDATA, data):
        return fmt_id

    imexporter = data.get("imexporter")
    if imexporter is None:
        return fmt_id

    def _set_if_exists(const_name, value):
        pid = getattr(c4d_mod, const_name, None)
        if pid is not None:
            try:
                imexporter[pid] = value
            except Exception:
                pass

    _set_if_exists("USDEXPORTER_FILEFORMAT", 1)
    _set_if_exists("USDEXPORTER_GEOMETRY", True)
    _set_if_exists("USDEXPORTER_NORMALS", True)
    _set_if_exists("USDEXPORTER_UV", True)
    _set_if_exists("USDEXPORTER_VERTEXCOLORS", True)
    _set_if_exists("USDEXPORTER_CAMERAS", True)
    _set_if_exists("USDEXPORTER_MATERIALS", True)
    _set_if_exists("USDEXPORTER_SELECTED_ONLY", scope == "selected")
    return fmt_id


def _is_file_locked(filepath):
    """Return True if an existing file is write-locked by another process (e.g. Blender CacheFile)."""
    if not os.path.isfile(filepath):
        return False
    try:
        with open(filepath, "r+b"):
            return False
    except OSError:
        return True


def _cleanup_old_c4d_exports(out_dir, scene_name, keep=6):
    """Best-effort cleanup of older unlocked temp exports for scene_name."""
    try:
        prefix = f"{scene_name}_"
        candidates = []
        for fn in os.listdir(out_dir):
            if fn.startswith(prefix) and "_to_c4d" not in fn and fn.lower().endswith((".abc", ".usdc", ".usd")):
                fp = os.path.join(out_dir, fn)
                if os.path.isfile(fp):
                    candidates.append((os.path.getmtime(fp), fp))
        candidates.sort(key=lambda item: item[0], reverse=True)
        for _mtime, fp in candidates[keep:]:
            try:
                os.remove(fp)
            except OSError:
                pass
    except Exception:
        pass


def export_document_for_bridge(
    doc,
    export_dir=None,
    fmt="abc",
    scope="selected",
    range_mode="preview",
    scale_factor=0.01,
):
    """Export the active C4D document to Alembic or USD and return (ok, message, payload).

    Must be called on Cinema 4D's main thread.
    """
    if doc is None:
        return False, "No active Cinema 4D document.", None

    try:
        import c4d  # type: ignore
    except ImportError:
        return False, "Cinema 4D module not available.", None

    out_dir = (export_dir or "").strip() or os.path.join(tempfile.gettempdir(), "C4DToBlenderBridge")
    os.makedirs(out_dir, exist_ok=True)

    fmt_clean = "usdc" if str(fmt).lower() in ("usd", "usdc") else "abc"
    scene_name = _sanitize_name(doc.GetDocumentName() if hasattr(doc, "GetDocumentName") else "c4d_scene")
    _cleanup_old_c4d_exports(out_dir, scene_name, keep=6)
    filepath = os.path.join(out_dir, f"{scene_name}.{fmt_clean}")
    if _is_file_locked(filepath):
        stamp = time.strftime("%H%M%S") + f"_{int((time.time() % 1) * 1000):03d}"
        filepath = os.path.join(out_dir, f"{scene_name}_{stamp}.{fmt_clean}")

    fps, start_frame, end_frame, is_animated = _resolve_frame_range(doc, range_mode)

    if scope == "selected":
        active_objs = doc.GetActiveObjects(getattr(c4d, "GETACTIVEOBJECTFLAGS_CHILDREN", 1))
        if not active_objs:
            return False, "No objects selected. Select objects or switch Scope to Entire Scene.", None

    if fmt_clean == "abc":
        fmt_id = _configure_alembic_exporter(c4d, scope, start_frame, end_frame)
    else:
        fmt_id = _configure_usd_exporter(c4d, scope)

    save_flags = getattr(c4d, "SAVEDOCUMENTFLAGS_DONTADDTORECENTLIST", 1)
    saved = c4d.documents.SaveDocument(doc, filepath, save_flags, fmt_id)
    if (not saved or not os.path.isfile(filepath)) and not filepath.endswith(f"_{fmt_clean}"):
        # Fallback to timestamped filename if SaveDocument still hit a transient lock
        stamp = time.strftime("%H%M%S") + f"_{int((time.time() % 1) * 1000):03d}"
        filepath = os.path.join(out_dir, f"{scene_name}_{stamp}.{fmt_clean}")
        saved = c4d.documents.SaveDocument(doc, filepath, save_flags, fmt_id)
    if not saved or not os.path.isfile(filepath):
        return False, f"Cinema 4D failed to export {fmt_clean.upper()} to {filepath}.", None

    payload = {
        "action": "import",
        "format": fmt_clean,
        "filepath": filepath.replace("\\", "/"),
        "scene_name": scene_name,
        "fps": fps,
        "frame_start": start_frame,
        "frame_end": end_frame,
        "scale_factor": float(scale_factor),
        "is_animated": bool(is_animated),
    }
    return True, f"Exported {os.path.basename(filepath)}", payload


def export_and_send(
    doc,
    export_dir=None,
    fmt="abc",
    scope="selected",
    range_mode="preview",
    scale_factor=0.01,
    host=DEFAULT_HOST,
    port=DEFAULT_BLENDER_PORT,
):
    """Export active C4D scene/selection and notify Blender in one step."""
    ok, msg, payload = export_document_for_bridge(
        doc=doc,
        export_dir=export_dir,
        fmt=fmt,
        scope=scope,
        range_mode=range_mode,
        scale_factor=scale_factor,
    )
    if not ok or payload is None:
        return False, False, msg, ""

    sent_ok, _resp, tcp_msg = send_tcp_message(payload, host=host, port=port)
    if sent_ok:
        return True, True, f"Sent to Blender ({os.path.basename(payload['filepath'])})", payload["filepath"]
    return True, False, f"Exported to disk — {tcp_msg} ({payload['filepath']})", payload["filepath"]
