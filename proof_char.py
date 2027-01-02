"""Proof 1: a realistic human from MPFB2 (MakeHuman), lit and rendered with Cycles, vertical."""
import glob
import inspect
import io
import math
import os
import re
import shutil
import sys
import time
import traceback
import urllib.request
import zipfile

import bpy
import addon_utils
from mathutils import Vector


def log(*a):
    print(*a, flush=True)


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=120).read()


ext = bpy.utils.user_resource("EXTENSIONS", path="user_default", create=True)
shutil.copytree("/tmp/mpfb2/src/mpfb", ext + "/mpfb", dirs_exist_ok=True)
repos = bpy.context.preferences.extensions.repos
log("repos", [(r.module, r.enabled) for r in repos])
if not any(r.module == "user_default" for r in repos):
    repos.new(name="User Default", module="user_default")
addon_utils.extensions_refresh(ensure_wheels=False)
addon_utils.enable("bl_ext.user_default.mpfb", default_set=True, handle_error=lambda e: traceback.print_exc())
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.locationservice import LocationService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

log("location api", [n for n in dir(LocationService) if "user" in n])
data = LocationService.get_user_data()
log("user data", data)
for n in ("create_human", "add_builtin_rig", "add_mhclo_asset", "set_character_skin"):
    log(n, inspect.signature(getattr(HumanService, n)))

# asset packs (CC0): find the download links on the project's own pages
index = "https://static.makehumancommunity.org/assets/assetpacks.html"
zips = []
try:
    html = get(index).decode("utf8", "ignore")
    pages = sorted(set(re.findall(r'href="([^"]*assetpacks/[^"]+[.]html)"', html)))
    log("pack pages", len(pages), pages[:30])
    for p in pages:
        if re.search("system|hair|shirt|pants|dress|suit|shoes|skins|faceunit|viseme|hat", p):
            u = urllib.parse.urljoin(index, p)
            zips += re.findall(r'https?://[^"<> ]+[.]zip', get(u).decode("utf8", "ignore"))
except Exception:
    traceback.print_exc()
want = ("system_assets", "faceunits01", "visemes", "shirts01_cc0", "pants01_cc0", "shoes01_cc0", "suits01_cc0")
zips = [z for z in dict.fromkeys(zips) if "files1." in z and any(w in z for w in want)]
if not any("system_assets" in z for z in zips):
    zips.insert(0, "https://files1.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip")
log("zips", zips)
for z in zips:
    try:
        t = time.time()
        zipfile.ZipFile(io.BytesIO(get(z))).extractall(data)
        log("unpacked", z.split("/")[-1], "%.0fs" % (time.time() - t))
    except Exception as e:
        log("pack failed", z, e)

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
macro = TargetService.get_default_macro_info_dict()
macro.update(gender=1.0, age=0.5, weight=0.45, muscle=0.55)
mesh = HumanService.create_human(macro_detail_dict=macro)
log("human", mesh.name, len(mesh.data.vertices))
try:
    rig = HumanService.add_builtin_rig(mesh, "mixamo")
    log("rig", len(rig.data.bones), [b.name for b in rig.data.bones][:6])
except Exception:
    traceback.print_exc()


def assets(kind, ext="mhclo"):
    return sorted(glob.glob(os.path.join(data, kind, "**", "*." + ext), recursive=True))


for kind in ("clothes", "eyes", "hair", "eyebrows", "eyelashes", "teeth", "skins"):
    found = assets(kind, "mhmat" if kind == "skins" else "mhclo")
    log(kind, len(found), [os.path.basename(f) for f in found][:25])


def pick(kind, *words):
    found = assets(kind)
    for w in words:
        for f in found:
            if w in os.path.basename(f).lower():
                return f
    return found[0] if found else None


wanted = [(pick("eyes", "high"), "Eyes"), (pick("eyebrows", "001"), "Eyebrows"), (pick("eyelashes", "01"), "Eyelashes"), (pick("teeth", "base"), "Teeth"),
          (pick("hair", "short02", "short"), "Hair"), (pick("clothes", "male_casualsuit01", "casualsuit", "shirt"), "Clothes"), (pick("clothes", "shoes01", "shoe"), "Clothes")]
for path, kind in wanted:
    if path:
        try:
            HumanService.add_mhclo_asset(path, mesh, asset_type=kind)
            log("added", os.path.basename(path))
        except Exception:
            traceback.print_exc()
skins = assets("skins", "mhmat")
if skins:
    skin = next((s for s in skins if "young" in s.lower() and "male" in os.path.basename(s).lower() and "female" not in s.lower()), skins[0])
    try:
        HumanService.set_character_skin(skin, mesh)
        log("skin", os.path.basename(skin))
    except Exception:
        traceback.print_exc()

# feelings: the face units are shape keys on the skin
units = glob.glob(os.path.join(data, "**", "*.target*"), recursive=True)
faces = [u for u in units if re.search("jaw|brow|mouth|eye|nose|cheek", os.path.basename(u), re.I) and "faceunit" in u.lower()]
if not faces:
    faces = [u for u in units if re.search("browDown|mouthFrown|jawOpen|eyeSquint|noseSneer", os.path.basename(u), re.I)]
log("face units", len(faces), [os.path.basename(u) for u in faces][:12])
log("load_target", inspect.signature(TargetService.load_target))
for word, weight in (("browDown", 1.0), ("mouthFrown", 0.8), ("eyeSquint", 0.5), ("noseSneer", 0.6), ("jawOpen", 0.2)):
    for u in faces:
        if word.lower() in os.path.basename(u).lower():
            try:
                TargetService.load_target(mesh, u, weight=weight)
                log("expression", os.path.basename(u))
            except Exception as e:
                log("expression failed", e)

# cinematic light, lens and depth of field
sc = bpy.context.scene
bpy.context.view_layer.update()
top = max((mesh.matrix_world @ Vector(c)).z for c in mesh.bound_box)
log("height", top)
head = Vector((0, 0, top * 0.915))


def light(kind, loc, energy, color, size=1.0):
    d = bpy.data.lights.new(kind, kind)
    d.energy, d.color = energy, color
    if kind == "AREA":
        d.size = size
    o = bpy.data.objects.new(kind, d)
    sc.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (head - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return o


s = top / 1.75
light("AREA", (1.6 * s, -2.0 * s, 2.4 * s), 90 * s * s, (1.0, 0.82, 0.62), 1.2 * s)
light("AREA", (-2.2 * s, -1.0 * s, 1.6 * s), 25 * s * s, (0.6, 0.72, 1.0), 2.0 * s)
light("AREA", (-0.8 * s, 1.8 * s, 2.6 * s), 110 * s * s, (1.0, 0.7, 0.45), 0.6 * s)
sc.world = bpy.data.worlds.new("w")
sc.world.use_nodes = True
bg = sc.world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.05, 0.035, 0.028, 1)
bpy.ops.mesh.primitive_plane_add(size=60)
for i in range(40):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.03 * s, location=(((i * 37) % 23 - 11) * 0.22 * s, (4 + i % 5) * s, (0.6 + (i * 13) % 9 * 0.24) * s))
    m = bpy.data.materials.new("glow")
    m.use_nodes = True
    n = m.node_tree.nodes["Principled BSDF"]
    n.inputs["Emission Color"].default_value = (1.0, 0.55, 0.2, 1)
    n.inputs["Emission Strength"].default_value = 6
    bpy.context.object.data.materials.append(m)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = 48
sc.cycles.use_denoising = True
sc.view_settings.view_transform = "AgX"
sc.render.resolution_x, sc.render.resolution_y = 540, 960
for name, target, dist, lens, fstop in (("close", head, 1.25 * s, 75, 1.8), ("full", Vector((0, 0, top * 0.52)), 4.6 * s, 55, 2.8)):
    cam.location = target + Vector((0.38 * dist, -0.92 * dist, 0.04 * dist))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    cam.data.dof.use_dof = True
    cam.data.dof.focus_distance = (target - cam.location).length - 0.07 * s
    cam.data.dof.aperture_fstop = fstop
    sc.render.filepath = "/tmp/proof/%s.png" % name
    t = time.time()
    bpy.ops.render.render(write_still=True)
    log("rendered", name, "%.0fs" % (time.time() - t))
