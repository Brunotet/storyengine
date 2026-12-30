"""props: procedural generators. Every generator builds real geometry on demand from a few parameters and returns a
Prop (root object, anchors, optional per-frame update) -- nothing is pre-modelled.

Registry: GENERATORS[name](ctx, **params). Unknown nouns fall back to a labelled generic block (see gen_generic) and
are logged in ctx.missing so an optional text-to-3D step (TRELLIS / Hunyuan3D on a GPU) can build the real object later
without touching the shot list.
"""
import math
import random

import bmesh
import bpy
from mathutils import Vector


def srgb(c):
    """'#rrggbb' or (r,g,b) in sRGB 0-1 -> linear (r,g,b)."""
    if isinstance(c, str):
        c = c.lstrip("#")
        c = tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    f = lambda v: v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return tuple(f(v) for v in c)


_mat_cache = {}


def mat(name, color, metallic=0.0, rough=0.6, emit=0.0):
    key = (name, color if isinstance(color, str) else tuple(color), metallic, rough, emit)
    if key in _mat_cache:
        return _mat_cache[key]
    lin = srgb(color)
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*lin, 1.0)
    m.metallic, m.roughness = metallic, rough
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    if b:
        b.inputs["Base Color"].default_value = (*lin, 1.0)
        b.inputs["Metallic"].default_value = metallic
        b.inputs["Roughness"].default_value = rough
        if emit > 0:
            b.inputs["Emission Color"].default_value = (*lin, 1.0)
            b.inputs["Emission Strength"].default_value = emit
    _mat_cache[key] = m
    return m


class Prop:
    def __init__(self, name, root, anchors=None, update=None, height=1.0, objects=None):
        self.name, self.root, self.anchors, self.update, self.height = name, root, anchors or {}, update, height
        self.objects = objects or [root]


class Ctx:
    def __init__(self, scene, seed=7):
        self.scene, self.rng, self.missing = scene, random.Random(seed), []

    def collection(self, name):
        c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
        if c.name not in self.scene.collection.children:
            self.scene.collection.children.link(c)
        return c


def _obj(name, mesh, coll, material, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), parent=None):
    o = bpy.data.objects.new(name, mesh)
    coll.objects.link(o)
    o.location, o.rotation_euler, o.scale = loc, rot, scale
    if material:
        o.data.materials.append(material)
    if parent:
        o.parent = parent
    return o


def mesh_prim(kind, **kw):
    bm = bmesh.new()
    if kind == "cube":
        bmesh.ops.create_cube(bm, size=kw.get("size", 1.0))
    elif kind == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=kw.get("u", 16), v_segments=kw.get("v", 10), radius=kw.get("r", 0.5))
    elif kind == "ico":
        bmesh.ops.create_icosphere(bm, subdivisions=kw.get("sub", 2), radius=kw.get("r", 0.5))
    elif kind == "cyl":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=kw.get("seg", 16), radius1=kw.get("r", 0.5), radius2=kw.get("r2", kw.get("r", 0.5)), depth=kw.get("h", 1.0))
    elif kind == "cone":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=kw.get("seg", 12), radius1=kw.get("r", 0.5), radius2=0.0, depth=kw.get("h", 1.0))
    me = bpy.data.meshes.new(kind)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = kw.get("smooth", True)
    return me


OCCLUDERS = {"trunk", "pine", "boulder", "wall_l", "wall_r", "wall_back", "wall_front_l", "wall_front_r", "lintel", "ceiling", "column", "capital"}


def add(coll, kind, material, name=None, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), parent=None, **kw):
    o = _obj(name or kind, mesh_prim(kind, **kw), coll, material, loc, rot, scale, parent)
    if (name or kind) in OCCLUDERS:           # scenery that may block the camera: the director clears it from the line of sight
        o["occ"] = 1
        if (name or kind) == "ceiling":
            o["ceiling"] = 1
    return o


def empty(coll, name, loc=(0, 0, 0)):
    o = bpy.data.objects.new(name, None)
    coll.objects.link(o)
    o.location = loc
    return o


# ------------------------------------------------------------------------------------------------ mountain
def mountain_height(x, y, p):
    cx, cy, hgt, rad = p.get("peak_x", 26.0), p.get("peak_y", 34.0), p.get("peak_h", 15.0), p.get("peak_r", 20.0)
    h = hgt * math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * rad * rad))
    h += 0.5 * math.sin(x * 0.35) * math.cos(y * 0.31) + 0.25 * math.sin(x * 0.9 + y * 0.7)
    return h


def gen_mountain(ctx, origin=(0, 0, 0), seed=3, **p):
    coll = ctx.collection("env_mountain")
    root = empty(coll, "mountain_root", origin)
    N, S = 90, 130.0
    verts, faces = [], []
    for j in range(N + 1):
        for i in range(N + 1):
            x, y = -S / 2 + S * i / N, -S / 2 + S * j / N
            verts.append((x, y, mountain_height(x, y, p)))
    for j in range(N):
        for i in range(N):
            a = j * (N + 1) + i
            faces.append((a, a + 1, a + N + 2, a + N + 1))
    me = bpy.data.meshes.new("terrain")
    me.from_pydata(verts, [], faces)
    me.update()
    for poly in me.polygons:
        poly.use_smooth = True
    me.materials.append(mat("grass", "#6f9a4a", rough=0.95))
    me.materials.append(mat("rock", "#8a8478", rough=0.9))
    for poly in me.polygons:
        zc = sum(me.vertices[v].co.z for v in poly.vertices) / 4
        poly.material_index = 1 if zc > p.get("rock_line", 9.0) else 0
    _obj("terrain", me, coll, None, parent=root)
    rng = random.Random(seed)
    trail_pts = [(-24, -20), (-14, -12), (-4, -2), (6, 6), (12, 14)]
    import bmesh
    from mathutils.bvhtree import BVHTree
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    tree = BVHTree.FromPolygons([v.co.copy() for v in me.vertices], [list(f.vertices) for f in me.polygons])

    def gz(x, y):
        hit = tree.ray_cast(Vector((x, y, 200.0)), Vector((0.0, 0.0, -1.0)))[0]
        return hit.z if hit else mountain_height(x, y, p)
    dirt = mat("dirt", "#a88b62", rough=1.0)
    path = []
    for (a, b) in zip(trail_pts[:-1], trail_pts[1:]):
        path += [(a[0] + (b[0] - a[0]) * k / 40, a[1] + (b[1] - a[1]) * k / 40) for k in range(40)]
    path.append(trail_pts[-1])
    tv, tf = [], []
    for i, (x, y) in enumerate(path):
        (x0, y0), (x1, y1) = path[max(i - 1, 0)], path[min(i + 1, len(path) - 1)]
        ln = math.hypot(x1 - x0, y1 - y0) or 1.0
        nx, ny, wid = -(y1 - y0) / ln, (x1 - x0) / ln, 0.9 + 0.12 * math.sin(i * 0.37)
        for side in (-1, -0.5, 0, 0.5, 1):
            px, py = x + nx * wid * side, y + ny * wid * side
            tv.append((px, py, gz(px, py) + 0.035))
    for i in range(len(path) - 1):
        for k in range(4):
            a = i * 5 + k
            tf.append((a, a + 5, a + 6, a + 1))
    tm = bpy.data.meshes.new("trail")
    tm.from_pydata(tv, [], tf)
    tm.update()
    _obj("trail", tm, coll, dirt, parent=root)
    pine_m, trunk_m = mat("pine", "#2f6b3a", rough=0.9), mat("trunk", "#5a3d28", rough=1.0)
    for _ in range(p.get("trees", 70)):
        x, y = rng.uniform(-50, 50), rng.uniform(-50, 55)
        if min(math.hypot(x - tx, y - ty) for tx, ty in path) < 4.5 or mountain_height(x, y, p) > 8:
            continue
        z, s = mountain_height(x, y, p), rng.uniform(0.8, 1.7)
        add(coll, "cyl", trunk_m, "trunk", loc=(x, y, z + 0.5 * s), scale=(0.18 * s, 0.18 * s, s), r=1.0, h=1.0, seg=6, parent=root)
        for (r_, h_, dz) in ((1.4, 2.0, 1.6), (1.1, 1.8, 2.7), (0.75, 1.5, 3.6)):
            add(coll, "cone", pine_m, "pine", loc=(x, y, z + dz * s), scale=(s, s, s), r=r_, h=h_, seg=8, parent=root)
    rock = mat("rock2", "#8a8478", rough=0.9)
    for _ in range(p.get("rocks", 28)):
        x, y = rng.uniform(-45, 45), rng.uniform(-45, 50)
        z, s = mountain_height(x, y, p), rng.uniform(0.3, 1.1)
        add(coll, "ico", rock, "boulder", loc=(x, y, z + 0.2 * s), scale=(s * 1.3, s, s * 0.7), rot=(0, 0, rng.uniform(0, 6)), r=0.7, sub=1, parent=root)
    anchors = {"trail_start": (-20, -17), "trail_mid": (-9, -7), "trail_high": (0, 2), "flower_spot": (6, 6), "summit_view": (12, 14),
               "meadow": (-12, 6), "cave_mouth": (14, 17)}
    pts = {k: Vector((v[0], v[1], mountain_height(v[0], v[1], p))) for k, v in anchors.items()}
    return Prop("mountain", root, anchors=pts, objects=[root], height=mountain_height(0, 0, p)), gz


# ------------------------------------------------------------------------------------------------ treasure hall
def gen_treasure_hall(ctx, origin=(300, 0, 0), seed=5, **p):
    coll = ctx.collection("env_hall")
    root = empty(coll, "hall_root", origin)
    rng = random.Random(seed)
    stone, dark, gold_m = mat("stone", "#7b7468", rough=0.95), mat("darkstone", "#4b463f", rough=0.95), mat("gold", "#f2b01e", metallic=1.0, rough=0.25)
    W, L, Hh = 18.0, 26.0, 8.0
    add(coll, "cube", dark, "floor", loc=(0, 0, -0.25), scale=(W, L, 0.5), size=1.0, parent=root)
    add(coll, "cube", stone, "wall_l", loc=(-W / 2, 0, Hh / 2), scale=(0.6, L, Hh), size=1.0, parent=root)
    add(coll, "cube", stone, "wall_r", loc=(W / 2, 0, Hh / 2), scale=(0.6, L, Hh), size=1.0, parent=root)
    add(coll, "cube", stone, "wall_back", loc=(0, L / 2, Hh / 2), scale=(W, 0.6, Hh), size=1.0, parent=root)
    add(coll, "cube", stone, "wall_front_l", loc=(-W / 2 + 3.0, -L / 2, Hh / 2), scale=(6.0, 0.6, Hh), size=1.0, parent=root)
    add(coll, "cube", stone, "wall_front_r", loc=(W / 2 - 3.0, -L / 2, Hh / 2), scale=(6.0, 0.6, Hh), size=1.0, parent=root)
    add(coll, "cube", stone, "lintel", loc=(0, -L / 2, Hh - 1.2), scale=(6.0, 0.6, 2.4), size=1.0, parent=root)
    add(coll, "cube", dark, "ceiling", loc=(0, 0, Hh + 0.25), scale=(W, L, 0.5), size=1.0, parent=root)
    for i in range(5):
        for sx in (-1, 1):
            y = -L / 2 + 4 + i * 4.6
            add(coll, "cyl", stone, "column", loc=(sx * (W / 2 - 1.6), y, Hh / 2), scale=(0.7, 0.7, Hh), r=1.0, h=1.0, seg=14, parent=root)
            add(coll, "cube", dark, "capital", loc=(sx * (W / 2 - 1.6), y, Hh - 0.25), scale=(1.8, 1.8, 0.5), size=1.0, parent=root)
    coin_mesh = mesh_prim("cyl", r=0.09, h=0.025, seg=10)
    gem_cols = ["#e0115f", "#2d6cff", "#2bd16b", "#9b30ff", "#ffffff", "#ff8a1e"]

    def heap(cx, cy, radius, height, n_coins, n_gems):
        add(coll, "cone", gold_m, "gold_heap", loc=(cx, cy, height / 2), r=radius, h=height, seg=20, parent=root)
        for _ in range(n_coins):
            a, rr = rng.uniform(0, 6.283), radius * math.sqrt(rng.uniform(0, 1))
            z = max(0.0, height * (1 - rr / radius)) + 0.03
            _obj("coin", coin_mesh, coll, gold_m, loc=(cx + math.cos(a) * rr, cy + math.sin(a) * rr, z), rot=(rng.uniform(-.8, .8), rng.uniform(-.8, .8), rng.uniform(0, 6)), parent=root)
        for _ in range(n_gems):
            a, rr = rng.uniform(0, 6.283), radius * 0.9 * math.sqrt(rng.uniform(0, 1))
            z = max(0.0, height * (1 - rr / radius)) + 0.1
            gm = mat("gem_" + str(rng.randrange(99)), rng.choice(gem_cols), rough=0.05, emit=1.2)
            add(coll, "ico", gm, "gem", loc=(cx + math.cos(a) * rr, cy + math.sin(a) * rr, z), scale=(1, 1, 1.3), r=rng.uniform(0.08, 0.17), sub=1, parent=root)
    heap(-4.5, 6.0, 3.2, 2.2, 140, 40)
    heap(4.8, 7.0, 3.6, 2.6, 160, 46)
    heap(0.0, 10.5, 2.8, 1.8, 100, 30)
    chest_m = mat("chest", "#6a3d1b", rough=0.7)
    for (cx, cy) in ((-7.0, 1.0), (7.0, -1.0)):
        add(coll, "cube", chest_m, "chest", loc=(cx, cy, 0.4), scale=(1.6, 0.9, 0.8), size=1.0, parent=root)
        add(coll, "cyl", chest_m, "chest_lid", loc=(cx, cy, 0.95), rot=(0, math.radians(90), 0), scale=(0.35, 0.35, 1.6), r=1.0, h=1.0, seg=12, parent=root)
        add(coll, "cube", gold_m, "chest_gold", loc=(cx, cy, 0.85), scale=(1.4, 0.7, 0.2), size=1.0, parent=root)
    anchors = {"entrance": (0, -L / 2 + 1.2), "hall_center": (0, 0), "gold_left": (-4.5, 3.2), "gold_right": (4.8, 4.0), "gold_back": (0, 7.6), "exit_door": (0, -L / 2 + 0.4), "gold_center": (0, 5.0)}
    pts = {k: Vector((origin[0] + v[0], origin[1] + v[1], origin[2])) for k, v in anchors.items()}
    return Prop("treasure_hall", root, anchors=pts, objects=[root], height=Hh), (lambda x, y: origin[2])


# ------------------------------------------------------------------------------------------------ props
def gen_flower(ctx, color="#2d6cff", height=0.35, petals=6, **p):
    coll = ctx.collection("props")
    root = empty(coll, "flower")
    stem = mat("stem", "#3f7d2e", rough=0.9)
    add(coll, "cyl", stem, "stem", loc=(0, 0, height / 2), scale=(0.012, 0.012, height), r=1.0, h=1.0, seg=6, parent=root)
    for s in (-1, 1):
        add(coll, "ico", stem, "leaf", loc=(s * 0.04, 0, height * 0.35), rot=(0, s * 0.7, 0), scale=(0.07, 0.015, 0.03), r=1.0, sub=1, parent=root)
    pm = mat("petal_" + str(color), color, rough=0.5, emit=0.35)
    head = empty(coll, "flower_head", (0, 0, height))
    head.parent = root
    for k in range(petals):
        a = k * 2 * math.pi / petals
        add(coll, "ico", pm, "petal", loc=(math.cos(a) * 0.075, math.sin(a) * 0.075, 0), rot=(0, -0.35, a), scale=(0.085, 0.045, 0.016), r=1.0, sub=1, parent=head)
    add(coll, "ico", mat("pistil", "#ffd84a", rough=0.6), "pistil", loc=(0, 0, 0.015), r=0.032, sub=1, parent=head)

    def update(t, state):
        head.rotation_euler = (math.sin(t * 1.7) * 0.06, math.cos(t * 1.3) * 0.06, 0)
    return Prop("flower", root, update=update, height=height)


def gen_hat(ctx, color="#7a5230", **p):
    coll = ctx.collection("props")
    root = empty(coll, "hat")
    m = mat("hat_" + color, color, rough=0.9)
    add(coll, "cyl", m, "brim", r=0.19, h=0.015, seg=20, parent=root)
    add(coll, "cyl", m, "crown", loc=(0, 0, 0.07), r=0.105, r2=0.085, h=0.14, seg=18, parent=root)
    add(coll, "cyl", mat("hatband", "#2b1d12"), "band", loc=(0, 0, 0.03), r=0.107, h=0.03, seg=18, parent=root)
    return Prop("hat", root, height=0.16)


def gen_cap(ctx, color="#c0392b", **p):
    coll = ctx.collection("props")
    root = empty(coll, "cap")
    add(coll, "cone", mat("cap_" + color, color, rough=0.9), "capcone", loc=(0, 0, 0.12), r=0.11, h=0.3, seg=16, parent=root)
    return Prop("cap", root, height=0.3)


def gen_parts(ctx, parts=(), **p):
    """Any object the brain designs: a list of simple shapes."""
    import bmesh
    coll = ctx.collection("props")
    root = empty(coll, "parts")
    top = 0.1
    for q in parts:
        bm = bmesh.new()
        if q["shape"] == "sphere":
            bmesh.ops.create_icosphere(bm, subdivisions=3, radius=0.5)
        elif q["shape"] in ("cylinder", "cone"):
            bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.5, radius2=0.5 if q["shape"] == "cylinder" else 0.0, depth=1.0)
        else:
            bmesh.ops.create_cube(bm, size=1.0)
        me = bpy.data.meshes.new("part")
        bm.to_mesh(me)
        bm.free()
        _obj("part", me, coll, mat("part_" + q["color"], q["color"]), loc=tuple(q["pos"]), rot=tuple(math.radians(a) for a in q["rot"]), scale=tuple(q["size"]), parent=root)
        top = max(top, q["pos"][2] + q["size"][2] / 2)
    return Prop("parts", root, height=top)


def gen_door(ctx, width=2.4, height=3.6, color="#5b3a1e", **p):
    coll = ctx.collection("props")
    root = empty(coll, "door")
    hinge = empty(coll, "door_hinge")
    hinge.parent = root
    m = mat("door_wood", color, rough=0.8)
    add(coll, "cube", m, "slab", loc=(width / 2, 0, height / 2), scale=(width, 0.12, height), size=1.0, parent=hinge)
    for z in (0.5, height - 0.5):
        add(coll, "cube", mat("iron", "#2a2a2e", metallic=0.8, rough=0.4), "strap", loc=(width / 2, -0.07, z), scale=(width * 0.9, 0.03, 0.12), size=1.0, parent=hinge)
    add(coll, "ico", mat("knob", "#d4a017", metallic=1.0, rough=0.3), "knob", loc=(width - 0.25, -0.1, height / 2), r=0.07, sub=1, parent=hinge)

    def update(t, st):
        hinge.rotation_euler = (0, 0, math.radians(st.get("angle", 90.0)))
    return Prop("door", root, anchors={"hinge": hinge}, update=update, height=height)


def gen_sheep(ctx, seed=0, **p):
    rng = random.Random(seed)
    coll = ctx.collection("props")
    root = empty(coll, "sheep")
    wool, skin, dark = mat("wool", "#f1ece0", rough=1.0), mat("sheepface", "#3a3330", rough=0.9), mat("hoof", "#2a2523")
    body = add(coll, "ico", wool, "body", loc=(0, 0, 0.62), scale=(0.62, 0.42, 0.42), r=1.0, sub=2, parent=root)
    add(coll, "ico", wool, "wool_top", loc=(0.0, 0, 0.84), scale=(0.5, 0.36, 0.2), r=1.0, sub=1, parent=root)
    head = add(coll, "ico", skin, "head", loc=(0.68, 0, 0.74), scale=(0.2, 0.14, 0.17), r=1.0, sub=1, parent=root)
    for s in (-1, 1):
        add(coll, "ico", skin, "ear", loc=(0.62, s * 0.16, 0.82), scale=(0.07, 0.05, 0.03), r=1.0, sub=1, parent=root)
    legs = []
    for lx, ly in ((0.35, 0.16), (0.35, -0.16), (-0.35, 0.16), (-0.35, -0.16)):
        pivot = empty(coll, "leg_pivot", (lx, ly, 0.42))
        pivot.parent = root
        add(coll, "cyl", dark, "leg", loc=(0, 0, -0.19), scale=(0.05, 0.05, 0.4), r=1.0, h=1.0, seg=6, parent=pivot)
        legs.append(pivot)
    phase = rng.uniform(0, 6.283)

    def update(t, st):
        sp = min(st.get("speed", 0.0), 2.5)
        amp = 0.55 * min(1.0, sp / 1.0)
        for k, lg in enumerate(legs):
            lg.rotation_euler = (0, math.sin(t * (4.0 + sp * 2.0) + phase + (0 if k in (0, 3) else math.pi)) * amp, 0)
        body.location.z = 0.62 + abs(math.sin(t * (4.0 + sp * 2.0) + phase)) * 0.03 * min(1.0, sp)
        head.rotation_euler = (0, math.sin(t * 0.9 + phase) * 0.12 + (0.5 if st.get("graze") else 0.0), 0)
    return Prop("sheep", root, update=update, height=0.9)


def gen_generic(ctx, label="object", color="#c0c0c0", size=0.5, **p):
    """Fallback for any noun with no generator: a labelled block. The request is logged so a text-to-3D model can build
    the real object later (ctx.missing)."""
    ctx.missing.append({"label": label, "size": size})
    coll = ctx.collection("props")
    root = empty(coll, "generic_" + label)
    add(coll, "cube", mat("generic", color, rough=0.7), label, loc=(0, 0, size / 2), scale=(size, size, size), size=1.0, parent=root)
    return Prop("generic:" + label, root, height=size)


GENERATORS = {"mountain": gen_mountain, "treasure_hall": gen_treasure_hall, "flower": gen_flower, "hat": gen_hat, "door": gen_door, "sheep": gen_sheep, "cap": gen_cap, "parts": gen_parts}
