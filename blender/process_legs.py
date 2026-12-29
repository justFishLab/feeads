"""Proses AvatarSample_B.vrm -> kaki saja + shell stoking, lalu ekspor GLB.

Preview visual TIDAK dirender oleh Blender: pipeline CI memakai Three.js
headless (preview/render.mjs) agar screenshot sesuai tampilan playable ad.

Jalankan dengan Blender headless:
  blender -b --factory-startup --python blender/process_legs.py

Env (opsional):
  INPUT_VRM         path .vrm (default: assets/source/AvatarSample_B.vrm relatif ke cwd/repo)
  OUTPUT_DIR        folder output (default: output)
  CUT_Z             tinggi potong paha dalam meter, dunia Z-up (default: 0.84)
  INCLUDE_TRIM      1 untuk men-generate trim bulu/pita/lonceng (default: 0; trim prosedural dimatikan sampai QA manual lolos)

Output:
  output/legs_processed.blend   scene bersih untuk dirapikan manual di Blender
  output/legs.glb               mesh kulit + stoking (statis, siap inspeksi Three.js)
  output/asset_info.json          metadata persiapan aset Blender
"""

import datetime
import json
import os
import sys

import bmesh
import bpy
from mathutils import Vector

# ---------------------------------------------------------------- setup

CUT_Z = float(os.environ.get("CUT_Z", "0.78"))
INCLUDE_TRIM = os.environ.get("INCLUDE_TRIM", "0") not in ("0", "false", "False", "")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT_VRM = os.environ.get(
    "INPUT_VRM", os.path.join(ROOT, "assets", "source", "AvatarSample_B.vrm")
)
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", os.path.join(ROOT, "output"))
os.makedirs(OUTPUT_DIR, exist_ok=True)

print(f"[process_legs] input={INPUT_VRM} cut_z={CUT_Z} include_trim={INCLUDE_TRIM}")

bpy.ops.wm.read_factory_settings(use_empty=True)
result = bpy.ops.preferences.addon_enable(module="io_scene_vrm")
if result != {"FINISHED"}:
    raise RuntimeError(f"Gagal mengaktifkan VRM addon: {result}")
result = bpy.ops.import_scene.vrm(filepath=INPUT_VRM)
if result != {"FINISHED"}:
    raise RuntimeError(f"Gagal import VRM: {result}")

body = bpy.data.objects.get("Body")
if body is None:
    raise RuntimeError("Objek 'Body' tidak ditemukan setelah import VRM")

# Hapus semua kecuali Body + Armature (Face/Hair/collider dibuang).
for ob in list(bpy.data.objects):
    if ob not in (body,) and ob.type != "ARMATURE":
        bpy.data.objects.remove(ob, do_unlink=True)

# Buang modifier outline MToon (berat & tidak perlu untuk kaki).
for mod in list(body.modifiers):
    if mod.type != "ARMATURE":
        body.modifiers.remove(mod)

# ---------------------------------------------------------------- crop kaki kulit

me = body.data
bm = bmesh.new()
bm.from_mesh(me)
bm.faces.ensure_lookup_table()
bm.verts.ensure_lookup_table()

skin_slot = 0  # slot material SKIN pada Body AvatarSample_B
# Bobot tulang kaki per verteks: dipakai untuk memilih permukaan kaki+telapak
# yang utuh termasuk area yang semula tertutup sepatu/celana pendek.
leg_group_idx = {
    i
    for i, g in enumerate(body.vertex_groups)
    if ("UpperLeg" in g.name or "LowerLeg" in g.name or g.name.endswith("_Foot") or "ToeBase" in g.name)
}
leg_weight = []
for v in me.vertices:
    w = 0.0
    for ge in v.groups:
        if ge.group in leg_group_idx:
            w += ge.weight
    leg_weight.append(w)

skin_slot = next(i for i, m in enumerate(me.materials) if m and "SKIN" in m.name)
shoe_slot = next(
    (i for i, m in enumerate(me.materials) if m and "shoe" in m.name.lower()), -1
)
to_delete = []
for face in bm.faces:
    center_world = body.matrix_world @ face.calc_center_median()
    avg_leg_w = sum(leg_weight[v.index] for v in face.verts) / max(1, len(face.verts))
    # Kulit kaki (dominan tulang kaki), ATAU kulit sepatu di bawah mata kaki
    # agar telapak/kaki utuh — pakaian lain (atasan/rok) TIDAK ikut.
    is_skin_leg = face.material_index == skin_slot and (avg_leg_w >= 0.25 or center_world.z < 0.5)
    # Face sepatu sengaja TIDAK ikut: bentuk telapak asli (kulit) lebih benar
    # untuk stoking; lubang bekas sepatu di punggung kaki ditambal per kaki di bawah.
    is_shoe_foot = False
    # Buang jaring panggul di tengah (x~0) di dekat potongan atas.
    is_pelvis_web = center_world.z > 0.73 and abs(center_world.x) < 0.012
    if center_world.z > CUT_Z or not (is_skin_leg or is_shoe_foot) or is_pelvis_web:
        to_delete.append(face)
bmesh.ops.delete(bm, geom=to_delete, context="FACES")
loose = [v for v in bm.verts if not v.link_faces]
if loose:
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
bm.to_mesh(me)
bm.free()
me.update()

for poly in me.polygons:
    poly.use_smooth = True

print(f"[process_legs] setelah crop: verts={len(me.vertices)} polys={len(me.polygons)}")

# Pisahkan loose parts, gabung per sisi (kiri/kanan), tambal loop potongan ATAS per kaki.
bpy.context.view_layer.objects.active = body
body.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.separate(type="LOOSE")
bpy.ops.object.mode_set(mode="OBJECT")

fragments = [ob for ob in bpy.data.objects if ob.type == "MESH" and ob.name.startswith("Body")]


def _center_x(ob):
    if not ob.data.vertices:
        return 0.0
    return sum((ob.matrix_world @ v.co).x for v in ob.data.vertices) / len(ob.data.vertices)


leg_objects = []
for side, xsign in (("R", -1), ("L", 1)):
    # Regenerate daftar fragmen: join pada sisi pertama menghapus objek fragmennya.
    fragments = [ob for ob in bpy.data.objects if ob.type == "MESH" and ob.name.startswith("Body")]
    parts = [ob for ob in fragments if (_center_x(ob) < 0) == (xsign < 0)]
    if not parts:
        continue
    bpy.ops.object.select_all(action="DESELECT")
    for ob in parts:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    if len(parts) > 1:
        bpy.ops.object.join()
    leg = bpy.context.view_layer.objects.active
    leg.name = f"Legs_{side}_Skin"
    leg_objects.append(leg)
    print(f"[process_legs] {leg.name}: fragmen={len(parts)} verts={len(leg.data.vertices)} polys={len(leg.data.polygons)} center_x={_center_x(leg):.3f}")

# Tambal HANYA lubang potongan atas tiap kaki (jangan lubang lain, agar tidak
# tercipta wajah penutup yang menyilang antar-kaki).
for ob in leg_objects:
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    boundary_edges = [
        e
        for e in bm.edges
        if len(e.link_faces) == 1
        and (
            all((ob.matrix_world @ v.co).z > CUT_Z - 0.07 for v in e.verts)
            or all((ob.matrix_world @ v.co).z < 0.22 for v in e.verts)
        )
    ]
    top_edges = [
        e
        for e in boundary_edges
        if all((ob.matrix_world @ v.co).z > CUT_Z - 0.07 for v in e.verts)
    ]
    foot_edges = [
        e
        for e in boundary_edges
        if all((ob.matrix_world @ v.co).z < 0.22 for v in e.verts)
    ]
    if top_edges:
        try:
            bmesh.ops.holes_fill(bm, edges=top_edges, sides=0)
        except Exception as exc:
            print(f"[process_legs] holes_fill atas {ob.name} dilewati: {exc}")

    # Lubang punggung kaki: jangan ditambal fan segitiga datar (terlihat seperti
    # kertas putih). Buat cap kubah dua ring yang mengikuti loop batas.
    if foot_edges:
        try:
            verts_by_index = {v.index: v for v in bm.verts}
            graph = {}
            for e in foot_edges:
                a, b = e.verts[0].index, e.verts[1].index
                graph.setdefault(a, []).append(b)
                graph.setdefault(b, []).append(a)

            visited = set()
            components = []
            for start_idx in graph:
                if start_idx in visited:
                    continue
                stack = [start_idx]
                comp = set()
                visited.add(start_idx)
                while stack:
                    cur = stack.pop()
                    comp.add(cur)
                    for nb in graph.get(cur, []):
                        if nb not in visited:
                            visited.add(nb)
                            stack.append(nb)
                components.append(comp)

            for comp in components:
                adj = {i: [j for j in graph.get(i, []) if j in comp] for i in comp}
                loop_idx = None
                if adj and all(len(adj[i]) == 2 for i in adj):
                    start_loop = next(iter(adj))
                    ordered = [start_loop]
                    prev = -1
                    cur = start_loop
                    valid = True
                    while True:
                        a, b = adj[cur]
                        nxt = a if a != prev else b
                        if nxt == start_loop:
                            break
                        ordered.append(nxt)
                        prev, cur = cur, nxt
                        if len(ordered) > len(adj):
                            valid = False
                            break
                    if valid and len(ordered) == len(adj):
                        loop_idx = ordered

                if loop_idx is None:
                    fallback_edges = [
                        e for e in foot_edges
                        if e.verts[0].index in comp and e.verts[1].index in comp
                    ]
                    print(f"[process_legs] foot cap {ob.name}: loop tidak teratur, fallback holes_fill ({len(fallback_edges)} edges)")
                    bmesh.ops.holes_fill(bm, edges=fallback_edges, sides=0)
                    continue

                loop_verts = [verts_by_index[i] for i in loop_idx]
                pts = [v.co.copy() for v in loop_verts]
                centroid = sum(pts, Vector((0.0, 0.0, 0.0))) / len(pts)
                lower_pts = [
                    v.co.copy()
                    for v in bm.verts
                    if (ob.matrix_world @ v.co).z < 0.30
                ]
                interior = (
                    sum(lower_pts, Vector((0.0, 0.0, 0.0))) / len(lower_pts)
                    if lower_pts
                    else centroid + Vector((0.0, 0.0, -0.10))
                )

                normal = Vector((0.0, 0.0, 0.0))
                for i, pt in enumerate(pts):
                    qt = pts[(i + 1) % len(pts)]
                    normal.x += (pt.y - qt.y) * (pt.z + qt.z)
                    normal.y += (pt.z - qt.z) * (pt.x + qt.x)
                    normal.z += (pt.x - qt.x) * (pt.y + qt.y)

                desired = centroid - interior
                if desired.length < 1e-6:
                    desired = Vector((0.0, -0.4, 1.0))
                desired.normalize()
                desired = (desired + Vector((0.0, -0.25, 0.35))).normalized()
                if normal.length > 1e-9 and normal.normalized().dot(desired) < 0:
                    loop_verts.reverse()
                    pts.reverse()

                inner_verts = []
                for v in loop_verts:
                    inner_pt = v.co.copy().lerp(centroid, 0.48) + desired * 0.009
                    inner_verts.append(bm.verts.new(inner_pt))
                center_vert = bm.verts.new(centroid + desired * 0.016)
                bm.verts.ensure_lookup_table()

                count = len(loop_verts)
                for i in range(count):
                    j = (i + 1) % count
                    bm.faces.new((loop_verts[i], loop_verts[j], inner_verts[j], inner_verts[i]))
                    bm.faces.new((center_vert, inner_verts[i], inner_verts[j]))
                bm.faces.ensure_lookup_table()
                verts_by_index = {v.index: v for v in bm.verts}
                print(f"[process_legs] foot cap {ob.name}: loop={count} verts, desired={tuple(round(x, 3) for x in desired)}")
        except Exception as exc:
            print(f"[process_legs] foot cap {ob.name} gagal, fallback holes_fill: {exc}")
            try:
                bmesh.ops.holes_fill(bm, edges=foot_edges, sides=0)
            except Exception as exc2:
                print(f"[process_legs] foot holes_fill fallback {ob.name} juga gagal: {exc2}")
    try:
        bm.normal_update()
    except Exception:
        pass
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    for poly in ob.data.polygons:
        poly.use_smooth = True

# ---------------------------------------------------------------- material sederhana

def _set_input(node, name, value):
    if name in node.inputs:
        node.inputs[name].default_value = value


def principled_material(name, base_color, roughness=0.5, sheen=0.0, metallic=0.0, subsurface=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    _set_input(bsdf, "Base Color", (*base_color, 1.0))
    _set_input(bsdf, "Roughness", roughness)
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Sheen Weight", sheen)
    _set_input(bsdf, "Sheen", sheen)
    _set_input(bsdf, "Sheen Color", (*base_color, 1.0))
    if "Sheen Roughness" in bsdf.inputs:
        bsdf.inputs["Sheen Roughness"].default_value = 0.45
    if subsurface:
        _set_input(bsdf, "Subsurface Weight", subsurface)
        _set_input(bsdf, "Subsurface Color", (*base_color, 1.0))
        if "Subsurface Radius" in bsdf.inputs:
            bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.15)
    return mat


def add_noise_bump(mat, scale_xyz, strength=0.25, distance=0.002):
    """Bump mikro prosedural dari koordinat Generated (bebas UV atlas)."""
    try:
        nt = mat.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        tex = nt.nodes.new("ShaderNodeTexCoord")
        tex.location = (-600, -200)
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.location = (-420, -200)
        mapping.inputs["Scale"].default_value = scale_xyz
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.location = (-240, -200)
        noise.inputs["Scale"].default_value = 6.0
        noise.inputs["Detail"].default_value = 4.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (-60, -200)
        bump.inputs["Strength"].default_value = strength
        bump.inputs["Distance"].default_value = distance
        nt.links.new(tex.outputs["Generated"], mapping.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    except Exception as exc:
        print(f"[process_legs] noise bump {mat.name} dilewati: {exc}")


skin_mat = principled_material(
    "Skin_Preview", (0.25, 0.095, 0.05), roughness=0.62, sheen=0.2, subsurface=0.12
)
add_noise_bump(skin_mat, (60, 60, 60), strength=0.12, distance=0.001)
stocking_mat = principled_material(
    "Stocking_Red_Preview", (0.10, 0.002, 0.0015), roughness=0.74, sheen=1.0
)
add_noise_bump(stocking_mat, (180, 180, 420), strength=0.18, distance=0.001)
fur_mat = principled_material("Trim_Fur_White", (0.85, 0.83, 0.80), roughness=1.0, sheen=1.0)
add_noise_bump(fur_mat, (90, 90, 90), strength=0.55, distance=0.008)
bow_mat = principled_material("Bow_Red_Velvet", (0.16, 0.004, 0.003), roughness=0.7, sheen=1.0)
bell_mat = principled_material("Bell_Gold", (0.9, 0.45, 0.08), roughness=0.28, metallic=1.0)

stocking_objects = []
for ob in list(leg_objects):
    ob.data.materials.clear()
    ob.data.materials.append(skin_mat)
    # shell stoking: duplikat mesh digeser sepanjang normal
    shell = ob.copy()
    shell.data = ob.data.copy()
    shell.name = ob.name.replace("_Skin", "_Stocking")
    bpy.context.collection.objects.link(shell)
    shell.data.materials.clear()
    shell.data.materials.append(stocking_mat)
    shell.data.update()
    for v in shell.data.vertices:
        v.co = v.co + v.normal * 0.0025
    shell.data.update()
    stocking_objects.append(shell)

# Trim atas stoking (band bulu) + pita + lonceng, meniru video referensi.
trim_objects = []
for ob in (leg_objects if INCLUDE_TRIM else []):
    side = ob.name.split("_")[1]
    try:
        top_verts = [
            ob.matrix_world @ v.co
            for v in ob.data.vertices
            if (ob.matrix_world @ v.co).z > CUT_Z - 0.09
        ]
        if not top_verts:
            continue
        cx = sum(v.x for v in top_verts) / len(top_verts)
        cy = sum(v.y for v in top_verts) / len(top_verts)
        rx = (max(v.x for v in top_verts) - min(v.x for v in top_verts)) / 2
        ry = (max(v.y for v in top_verts) - min(v.y for v in top_verts)) / 2

        bpy.ops.mesh.primitive_torus_add(
            major_segments=48,
            minor_segments=12,
            major_radius=1.0,
            minor_radius=0.15,
            location=(cx, cy, CUT_Z - 0.015),
        )
        trim = bpy.context.object
        trim.name = f"Trim_Fur_{side}"
        trim.scale = (rx + 0.003, ry + 0.003, 0.105)
        trim.data.materials.append(fur_mat)
        trim_objects.append(trim)

        # Pita di depan (depan badan = -Y): dua loop + simpul, lonceng di bawahnya.
        front_y = cy - ry - 0.012
        bow_z = CUT_Z - 0.018
        knot_pos = (cx, front_y - 0.006, bow_z)
        for sgn, nm in ((-1, "L"), (1, "R")):
            bpy.ops.mesh.primitive_uv_sphere_add(
                segments=24, ring_count=12, radius=1.0,
                location=(cx + sgn * 0.023, front_y - 0.010, bow_z),
            )
            loop = bpy.context.object
            loop.name = f"Bow_Loop_{side}_{nm}"
            loop.scale = (0.025, 0.009, 0.015)
            loop.rotation_euler = (0.0, 0.0, -sgn * 0.45)
            loop.data.materials.append(bow_mat)
            trim_objects.append(loop)
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=20, ring_count=10, radius=1.0, location=knot_pos
        )
        knot = bpy.context.object
        knot.name = f"Bow_Knot_{side}"
        knot.scale = (0.011, 0.008, 0.010)
        knot.data.materials.append(bow_mat)
        trim_objects.append(knot)

        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=24, ring_count=12, radius=0.0105,
            location=(cx, front_y - 0.006, bow_z - 0.030),
        )
        bell = bpy.context.object
        bell.name = f"Bell_{side}"
        bell.data.materials.append(bell_mat)
        trim_objects.append(bell)
        print(f"[process_legs] trim {side}: center=({cx:.3f},{cy:.3f}) rx={rx:.3f} ry={ry:.3f}")
    except Exception as exc:
        print(f"[process_legs] trim {side} dilewati: {exc}")

# ---------------------------------------------------------------- ekspor

blend_path = os.path.join(OUTPUT_DIR, "legs_processed.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print(f"[process_legs] blend -> {blend_path}")

export_objects = leg_objects + stocking_objects + trim_objects
for ob in bpy.data.objects:
    ob.select_set(ob in export_objects)
if bpy.context.view_layer.objects.active not in export_objects:
    bpy.context.view_layer.objects.active = export_objects[0]

glb_path = os.path.join(OUTPUT_DIR, "legs.glb")
bpy.ops.export_scene.gltf(
    filepath=glb_path,
    export_format="GLB",
    use_selection=True,
    export_apply=False,
    export_yup=True,
)
print(f"[process_legs] glb -> {glb_path}")

asset_info = {
    "backend": "Blender headless asset preparation (no Blender render)",
    "blender_version": bpy.app.version_string,
    "cut_z": CUT_Z,
    "include_trim": INCLUDE_TRIM,
    "input_vrm": os.path.basename(INPUT_VRM),
    "prepared_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "objects": [
        {
            "name": ob.name,
            "vertices": len(ob.data.vertices),
            "polygons": len(ob.data.polygons),
        }
        for ob in export_objects
        if ob.type == "MESH"
    ],
    "outputs": sorted(os.listdir(OUTPUT_DIR)),
}
info_path = os.path.join(OUTPUT_DIR, "asset_info.json")
with open(info_path, "w", encoding="utf-8") as fh:
    json.dump(asset_info, fh, indent=2)
print(f"[process_legs] info -> {info_path}: {asset_info}")
print("[process_legs] SELESAI")
