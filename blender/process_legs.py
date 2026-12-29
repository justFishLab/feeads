"""Proses AvatarSample_B.vrm -> kaki saja + shell stoking, lalu render preview.

Jalankan dengan Blender headless:
  blender -b --factory-startup --python blender/process_legs.py

Env (opsional):
  INPUT_VRM         path .vrm (default: assets/source/AvatarSample_B.vrm relatif ke cwd/repo)
  OUTPUT_DIR        folder output (default: output)
  CUT_Z             tinggi potong paha dalam meter, dunia Z-up (default: 0.84)
  PREVIEW_SAMPLES   sampel Cycles untuk preview (default: 24)
  RENDER_VIEWS      "front,side,back" (default: front,side)

Output:
  output/legs_processed.blend   scene bersih untuk dirapikan manual di Blender
  output/legs.glb               mesh kulit + stoking (statis, siap inspeksi Three.js)
  output/preview_front.png      render Cycles CPU
  output/preview_side.png
"""

import os
import sys

import bmesh
import bpy
from mathutils import Vector

# ---------------------------------------------------------------- setup

CUT_Z = float(os.environ.get("CUT_Z", "0.78"))
SAMPLES = int(os.environ.get("PREVIEW_SAMPLES", "24"))
VIEWS = [v.strip() for v in os.environ.get("RENDER_VIEWS", "front,side").split(",") if v.strip()]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT_VRM = os.environ.get(
    "INPUT_VRM", os.path.join(ROOT, "assets", "source", "AvatarSample_B.vrm")
)
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", os.path.join(ROOT, "output"))
os.makedirs(OUTPUT_DIR, exist_ok=True)

print(f"[process_legs] input={INPUT_VRM} cut_z={CUT_Z} samples={SAMPLES} views={VIEWS}")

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
    top_edges = [
        e
        for e in bm.edges
        if len(e.link_faces) == 1
        and (
            all((ob.matrix_world @ v.co).z > CUT_Z - 0.07 for v in e.verts)
            or all((ob.matrix_world @ v.co).z < 0.22 for v in e.verts)
        )
    ]
    if top_edges:
        try:
            bmesh.ops.holes_fill(bm, edges=top_edges, sides=0)
        except Exception as exc:
            print(f"[process_legs] holes_fill {ob.name} dilewati: {exc}")
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    for poly in ob.data.polygons:
        poly.use_smooth = True

# ---------------------------------------------------------------- material sederhana

def principled_material(name, base_color, roughness=0.5, sheen=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    for key, val in (("Sheen Weight", sheen), ("Sheen", sheen)):
        if key in bsdf.inputs:
            bsdf.inputs[key].default_value = val
    if "Sheen Color" in bsdf.inputs:
        bsdf.inputs["Sheen Color"].default_value = (*base_color, 1.0)
    return mat


skin_mat = principled_material("Skin_Preview", (0.36, 0.17, 0.10), roughness=0.55)
stocking_mat = principled_material("Stocking_Red_Preview", (0.55, 0.02, 0.015), roughness=0.38, sheen=0.6)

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

# ---------------------------------------------------------------- scene preview

scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = True
scene.cycles.device = "CPU"
scene.render.resolution_x = 540
scene.render.resolution_y = 960
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "AgX"

# Lantai penangkap bayangan
bpy.ops.mesh.primitive_plane_add(size=8, location=(0, 0, 0))
floor = bpy.context.object
floor.name = "Floor_Preview"
floor_mat = principled_material("Floor_Grey", (0.35, 0.35, 0.35), roughness=0.9)
floor.data.materials.append(floor_mat)

# Matahari + world terang agar preview CPU tetap murah
bpy.ops.object.light_add(type="SUN", location=(2.5, -3.0, 4.0))
sun = bpy.context.object
sun.name = "Sun_Preview"
sun.data.energy = 3.5
sun.rotation_euler = (0.9, 0.15, 0.7)

world = bpy.data.worlds.new("PreviewWorld")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.55, 0.55, 0.55, 1.0)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.7

# Target kamera di tengah kaki
bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0.45))
target = bpy.context.object
target.name = "PreviewTarget"

bpy.ops.object.camera_add()
cam = bpy.context.object
cam.name = "PreviewCamera"
cam.data.lens = 55
track = cam.constraints.new(type="TRACK_TO")
track.target = target
track.track_axis = "TRACK_NEGATIVE_Z"
track.up_axis = "UP_Y"
scene.camera = cam

# Untuk preview: tampilkan stoking saja (kulit disembunyikan), lantai tetap.
for ob in leg_objects:
    ob.hide_render = True
for ob in stocking_objects:
    ob.hide_render = False

camera_positions = {
    "front": Vector((0.0, -1.95, 0.52)),
    "side": Vector((1.95, 0.0, 0.52)),
    "back": Vector((0.0, 1.95, 0.52)),
}
for view in VIEWS:
    if view not in camera_positions:
        print(f"[process_legs] view '{view}' tidak dikenal, dilewati")
        continue
    cam.location = camera_positions[view]
    scene.render.filepath = os.path.join(OUTPUT_DIR, f"preview_{view}.png")
    bpy.ops.render.render(write_still=True)
    print(f"[process_legs] render -> {scene.render.filepath}")

# ---------------------------------------------------------------- ekspor

# Kembalikan visibilitas kulit untuk ekspor (shell stoking ikut).
for ob in leg_objects:
    ob.hide_render = False

blend_path = os.path.join(OUTPUT_DIR, "legs_processed.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print(f"[process_legs] blend -> {blend_path}")

export_objects = leg_objects + stocking_objects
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
print("[process_legs] SELESAI")
