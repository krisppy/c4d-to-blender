"""Alembic (.abc) / USD (.usdc) importer with in-place CacheFile reload and material preservation.

All functions in this module MUST run on Blender's main thread.
"""

import os
import re
import time

COLLECTION_NAME = "C4D_Import"
_NUMERIC_SUFFIX_RE = re.compile(r"\.\d{3}$")


def _norm_path(path):
    """Normalize a filesystem path for reliable cross-platform comparison."""
    return os.path.normcase(os.path.normpath(os.path.abspath(str(path))))


def _base_name(name):
    """Strip Blender's .001/.002 duplicate suffix for name matching."""
    return _NUMERIC_SUFFIX_RE.sub("", str(name or ""))


def get_or_create_collection(name=COLLECTION_NAME):
    """Return the target Blender collection, linking it to the active scene if needed."""
    import bpy  # type: ignore

    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    else:
        scene_root = bpy.context.scene.collection
        if col.name not in scene_root.children:
            try:
                scene_root.children.link(col)
            except RuntimeError:
                pass
    return col


def _is_placeholder_material(mat):
    """Return True if mat is None or an empty/unwired Alembic placeholder (e.g. 'default' with no output)."""
    if mat is None:
        return True
    if not getattr(mat, "use_nodes", False) or getattr(mat, "node_tree", None) is None:
        return True
    return not any(n.type == "OUTPUT_MATERIAL" for n in mat.node_tree.nodes)


def snapshot_collection_materials(col):
    """Capture existing material assignments for all objects in a collection."""
    snapshot = {}
    if col is None:
        return snapshot
    for obj in col.all_objects:
        if not hasattr(obj, "material_slots"):
            continue
        mats = [slot.material for slot in obj.material_slots]
        if any(not _is_placeholder_material(m) for m in mats):
            snapshot[obj.name] = mats
            base = _base_name(obj.name)
            snapshot.setdefault(base, mats)
    return snapshot


def restore_collection_materials(objects, snapshot):
    """Re-apply saved Blender materials onto freshly imported objects by name/slot."""
    if not snapshot:
        return 0
    restored = 0
    for obj in objects:
        if not hasattr(obj, "data") or obj.data is None or not hasattr(obj.data, "materials"):
            continue
        mats = snapshot.get(obj.name) or snapshot.get(_base_name(obj.name))
        if not mats:
            continue
        obj.data.materials.clear()
        for mat in mats:
            obj.data.materials.append(mat)
        restored += 1
    return restored


def rematch_scene_materials(objects):
    """Re-link imported material slots to existing Blender materials with matching base names.

    Useful when a hero mesh pushed from Blender returns from C4D MoGraph/Voronoi
    and Alembic/USD created fresh placeholder materials (e.g. 'HeroMat.001').
    """
    import bpy  # type: ignore

    imported_mats = set()
    for obj in objects:
        if not hasattr(obj, "data") or obj.data is None or not hasattr(obj.data, "materials"):
            continue
        for mat in obj.data.materials:
            if mat is not None:
                imported_mats.add(mat)

    existing_by_base = {}
    for mat in bpy.data.materials:
        if mat in imported_mats:
            continue
        base = _base_name(mat.name)
        # Prefer exact non-suffixed material if available
        if base not in existing_by_base or mat.name == base:
            existing_by_base[base] = mat

    if not existing_by_base:
        return 0

    rematched = 0
    for obj in objects:
        if not hasattr(obj, "data") or obj.data is None or not hasattr(obj.data, "materials"):
            continue
        obj_changed = False
        for idx, mat in enumerate(list(obj.data.materials)):
            if mat is None:
                continue
            base = _base_name(mat.name)
            target = existing_by_base.get(base)
            if target is not None and target != mat:
                obj.data.materials[idx] = target
                obj_changed = True
        if obj_changed:
            rematched += 1
    return rematched


def _get_or_create_mograph_color_material(attr_name):
    """Return a reusable Principled BSDF material driven by a Color Attribute node."""
    import bpy  # type: ignore

    mat_name = f"C4D_MoGraph_{attr_name}"
    existing = bpy.data.materials.get(mat_name)
    if existing is not None:
        return existing

    mat = bpy.data.materials.new(name=mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    if nt is None:
        return mat

    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    out_node = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out_node is None:
        out_node = nt.nodes.new("ShaderNodeOutputMaterial")
        out_node.location = (bsdf.location.x + 300.0, bsdf.location.y)

    surf_in = out_node.inputs.get("Surface")
    bsdf_out = bsdf.outputs.get("BSDF")
    if surf_in is not None and bsdf_out is not None and not surf_in.is_linked:
        nt.links.new(bsdf_out, surf_in)

    attr_node = nt.nodes.new("ShaderNodeAttribute")
    attr_node.attribute_name = attr_name
    attr_node.location = (bsdf.location.x - 260.0, bsdf.location.y)

    base_in = bsdf.inputs.get("Base Color")
    if base_in is not None:
        nt.links.new(attr_node.outputs["Color"], base_in)
    rough_in = bsdf.inputs.get("Roughness")
    if rough_in is not None:
        rough_in.default_value = 0.45
    return mat


def apply_mograph_color_materials(objects):
    """Auto-wire C4D MoGraph/Effector color attributes on objects without real Blender materials."""
    preferred = ("displayColor", "Cd", "Color", "color")
    wired = 0
    for obj in objects:
        if not hasattr(obj, "data") or obj.data is None:
            continue
        if not hasattr(obj.data, "materials") or not hasattr(obj.data, "color_attributes"):
            continue
        if any(not _is_placeholder_material(m) for m in obj.data.materials):
            continue

        attrs = list(obj.data.color_attributes)
        if not attrs:
            continue

        attr_names = [a.name for a in attrs if getattr(a, "name", "")]
        if not attr_names:
            continue

        chosen = next((p for p in preferred if p in attr_names), attr_names[0])
        mat = _get_or_create_mograph_color_material(chosen)
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        wired += 1
    return wired


def _find_matching_cachefile(filepath, col, scene_name=None):
    """Find an existing Blender CacheFile data-block referencing filepath or scene_name inside col."""
    import bpy  # type: ignore

    target = _norm_path(filepath)
    col_objs = set(col.all_objects) if col is not None else set()
    if not col_objs:
        return None

    used_cfs = []
    for obj in col_objs:
        for mod in getattr(obj, "modifiers", ()):
            cf = getattr(mod, "cache_file", None)
            if cf is not None and cf not in used_cfs:
                used_cfs.append(cf)
        for con in getattr(obj, "constraints", ()):
            cf = getattr(con, "cache_file", None)
            if cf is not None and cf not in used_cfs:
                used_cfs.append(cf)

    for cf in used_cfs:
        cf_path = bpy.path.abspath(cf.filepath) if cf.filepath else ""
        if cf_path and _norm_path(cf_path) == target:
            return cf

    if scene_name:
        stem_prefix = f"{scene_name}_".lower()
        stem_exact = scene_name.lower()
        for cf in used_cfs:
            cf_path = bpy.path.abspath(cf.filepath) if cf.filepath else ""
            cf_stem = os.path.splitext(os.path.basename(cf_path))[0].lower()
            if cf_stem == stem_exact or cf_stem.startswith(stem_prefix):
                return cf
    return None


def _clear_collection_objects(col):
    """Remove all objects inside a collection cleanly without touching saved materials."""
    import bpy  # type: ignore

    if col is None:
        return
    for obj in list(col.all_objects):
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:
            pass


def _move_objects_to_collection(objects, target_col):
    """Ensure every object in `objects` lives exclusively inside `target_col`."""
    for obj in objects:
        for existing_col in list(obj.users_collection):
            if existing_col != target_col:
                try:
                    existing_col.objects.unlink(obj)
                except RuntimeError:
                    pass
        if obj.name not in target_col.objects:
            try:
                target_col.objects.link(obj)
            except RuntimeError:
                pass


def handle_import(payload, scene=None, force_reimport=False):
    """Import or reload a C4D Alembic/USD export into Blender.

    Returns (ok: bool, summary_message: str, object_count: int).
    """
    import bpy  # type: ignore

    scene = scene or bpy.context.scene
    filepath = str(payload.get("filepath") or "").strip()
    if not filepath or not os.path.isfile(filepath):
        return False, f"File not found: {filepath}", 0

    fmt = str(payload.get("format") or "").lower()
    if not fmt:
        fmt = "usdc" if filepath.lower().endswith((".usd", ".usdc", ".usda", ".usdz")) else "abc"

    # Sync FPS & Frame Range if enabled
    if getattr(scene, "c4d_sync_timeline", True):
        fps = payload.get("fps")
        if isinstance(fps, (int, float)) and fps > 0:
            scene.render.fps = int(round(fps))
        f_start = payload.get("frame_start")
        f_end = payload.get("frame_end")
        if isinstance(f_start, int) and isinstance(f_end, int) and f_end >= f_start:
            scene.frame_start = f_start
            scene.frame_end = f_end

    # Resolve scale factor
    if getattr(scene, "c4d_auto_scale", True):
        scale = float(payload.get("scale_factor") or 0.01)
    else:
        scale = float(getattr(scene, "c4d_custom_scale", 0.01))

    update_in_place = bool(getattr(scene, "c4d_update_in_place", True)) and not force_reimport
    col = get_or_create_collection(COLLECTION_NAME)

    # Fast path: In-place Alembic CacheFile reload (zero disruption to shaders/modifiers)
    if fmt == "abc" and update_in_place:
        existing_cf = _find_matching_cachefile(filepath, col, scene_name=payload.get("scene_name"))
        if existing_cf is not None:
            existing_cf.filepath = filepath
            try:
                existing_cf.reload()
            except AttributeError:
                existing_cf.update_tag()
            bpy.context.view_layer.update()
            obj_count = len(col.all_objects)
            return True, f"Reloaded Alembic in place ({obj_count} objs, materials kept)", obj_count

    # Full import / material-preserving replace path
    keep_mats = bool(getattr(scene, "c4d_update_in_place", True))
    mat_snapshot = snapshot_collection_materials(col) if keep_mats else {}
    if col.all_objects:
        _clear_collection_objects(col)

    before_objs = set(bpy.data.objects)

    try:
        if fmt == "abc":
            bpy.ops.wm.alembic_import(
                filepath=filepath,
                scale=scale,
                as_background_job=False,
            )
        else:
            bpy.ops.wm.usd_import(
                filepath=filepath,
                scale=scale,
            )
    except Exception as exc:
        return False, f"Import failed ({fmt.upper()}): {exc}", 0

    new_objs = [o for o in bpy.data.objects if o not in before_objs]
    _move_objects_to_collection(new_objs, col)

    restored_count = restore_collection_materials(new_objs, mat_snapshot)
    rematched_count = rematch_scene_materials(new_objs) if keep_mats else 0
    mograph_mat_count = apply_mograph_color_materials(new_objs)
    bpy.context.view_layer.update()

    msg = f"Imported {len(new_objs)} objs ({fmt.upper()}, scale {scale:g})"
    kept_total = max(restored_count, rematched_count)
    if kept_total > 0:
        msg += f" — materials matched on {kept_total}"
    elif mograph_mat_count > 0:
        msg += " — MoGraph colors wired"
    return True, msg, len(new_objs)


def format_timestamp():
    """Return a compact local HH:MM:SS timestamp for the UI status box."""
    return time.strftime("%H:%M:%S")
