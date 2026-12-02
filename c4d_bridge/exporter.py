"""Blender -> Cinema 4D exporter (Alembic .abc / USD .usdc) for C4D to Blender."""

import os
import re
import tempfile
import time


def _sanitize_name(name):
    """Turn a Blender blend/object name into a safe filename stem."""
    stem = os.path.splitext(str(name or "blender_export"))[0]
    cleaned = re.sub(r"[^A-Za-z0-9_\-]+", "_", stem).strip("_")
    return cleaned or "blender_export"


def _filter_op_kwargs(op_func, candidate_kwargs):
    """Filter operator keyword arguments against RNA properties for Blender 4.2-5.3+ safety."""
    try:
        rna_props = set(op_func.get_rna_type().properties.keys())
        return {k: v for k, v in candidate_kwargs.items() if k in rna_props}
    except Exception:
        return candidate_kwargs


def _cleanup_old_exports(out_dir, tag="_to_c4d", keep=6):
    """Best-effort cleanup of older temp exports; silently skips Windows-locked files."""
    try:
        candidates = []
        for fn in os.listdir(out_dir):
            if tag in fn and fn.lower().endswith((".abc", ".usdc", ".usd")):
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


def export_selected_for_c4d(
    context,
    fmt="abc",
    animated=False,
    scale_factor=100.0,
    export_dir=None,
):
    """Export selected Blender objects to Alembic/USD and return (ok, msg, payload).

    Must be called on Blender's main thread.
    """
    import bpy  # type: ignore

    selected = list(getattr(context, "selected_objects", ()) or ())
    if not selected:
        return False, "Select at least one object in Blender to push to C4D.", None

    scene = context.scene
    out_dir = (export_dir or "").strip() or os.path.join(tempfile.gettempdir(), "C4DToBlenderBridge")
    os.makedirs(out_dir, exist_ok=True)
    _cleanup_old_exports(out_dir, tag="_to_c4d", keep=6)

    fmt_clean = "usdc" if str(fmt).lower() in ("usd", "usdc") else "abc"
    active = getattr(context, "active_object", None) or selected[0]
    blend_stem = os.path.basename(bpy.data.filepath) if bpy.data.filepath else active.name
    scene_name = _sanitize_name(blend_stem)
    stamp = time.strftime("%H%M%S") + f"_{int((time.time() % 1) * 1000):03d}"
    filepath = os.path.join(out_dir, f"{scene_name}_to_c4d_{stamp}.{fmt_clean}")

    fps = int(round(scene.render.fps / max(scene.render.fps_base, 1e-6)))
    if animated:
        f_start = int(scene.frame_start)
        f_end = int(scene.frame_end)
    else:
        cur = int(scene.frame_current)
        f_start = cur
        f_end = cur

    try:
        if fmt_clean == "abc":
            kwargs = _filter_op_kwargs(
                bpy.ops.wm.alembic_export,
                {
                    "filepath": filepath,
                    "selected": True,
                    "start": f_start,
                    "end": f_end,
                    "uvs": True,
                    "normals": True,
                    "vcolors": True,
                    "face_sets": True,
                    "global_scale": float(scale_factor),
                    "as_background_job": False,
                },
            )
            res = bpy.ops.wm.alembic_export(**kwargs)
        else:
            kwargs = _filter_op_kwargs(
                bpy.ops.wm.usd_export,
                {
                    "filepath": filepath,
                    "selected_objects_only": True,
                    "export_animation": bool(animated),
                    "export_uvmaps": True,
                    "export_normals": True,
                    "export_materials": True,
                },
            )
            res = bpy.ops.wm.usd_export(**kwargs)
    except Exception as exc:
        return False, f"Export failed ({fmt_clean.upper()}): {exc}", None

    if "CANCELLED" in res or not os.path.isfile(filepath):
        return False, f"Blender failed to export {fmt_clean.upper()} to {filepath}.", None

    payload = {
        "action": "import",
        "format": fmt_clean,
        "filepath": filepath.replace("\\", "/"),
        "scene_name": scene_name,
        "fps": fps,
        "frame_start": f_start,
        "frame_end": f_end,
        "scale_factor": float(scale_factor),
        "is_animated": bool(animated),
        "sync_timeline": bool(getattr(scene, "c4d_sync_timeline", True)),
    }
    return True, f"Exported {len(selected)} obj(s) ({fmt_clean.upper()})", payload
