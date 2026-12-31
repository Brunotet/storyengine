"""Places made on demand from building blocks. A house has a flat roof, outside stairs and a door that opens."""
import math
import random

import bpy
from mathutils import Vector

import props as P

SPOTS = {
    "house": {"front": (0, -3.5, 0), "door": (0, -0.8, 0), "street": (-6, -3, 0), "left": (-3.5, -2.5, 0), "right": (6, -2.5, 0),
              "stairs_bottom": (3.7, -1.7, 0), "stairs_top": (3.7, 4.0, 3.0), "roof": (0.5, 1.8, 3.1), "roof_edge": (-1.8, 1.1, 3.1)},
    "room": {"center": (0, 0, 0), "left": (-3, 0, 0), "right": (3, 0, 0), "near": (0, -2.5, 0), "far": (0, 3.2, 0), "table": (-2.2, 1.2, 0), "corner": (3.8, 3.2, 0), "door": (4.8, -1, 0)},
    "open": {"center": (0, 0, 0), "left": (-3.5, 0, 0), "right": (3.5, 0, 0), "near": (0, -3, 0), "far": (0, 7, 0), "path_start": (-7, -1, 0), "path_end": (7, 1, 0)},
    "market": {"center": (0, 0, 0), "left": (-3.5, 0, 0), "right": (3.5, 0, 0), "near": (0, -3, 0), "far": (0, 4.5, 0), "stall": (-4, 2.0, 0), "path_start": (-7, -1, 0), "path_end": (7, 1, 0)},
}


class Place:
    def __init__(self, name, origin):
        self.o = Vector(origin)
        self.coll = bpy.data.collections.new("env_" + name)
        bpy.context.scene.collection.children.link(self.coll)
        self.root = bpy.data.objects.new("root_" + name, None)
        self.coll.objects.link(self.root)
        self.walk, self.anchors, self.hinge, self.soap = [], {}, None, []

    def mesh(self, name, verts, faces, color, at=(0, 0, 0), parent=None, occ=False):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(v) for v in verts], [], faces)
        me.update()
        me.materials.append(P.mat("s_" + color, color, rough=0.9))
        o = bpy.data.objects.new(name, me)
        self.coll.objects.link(o)
        if parent:
            o.parent, o.location = parent, Vector(at)
        else:
            o.location = self.o + Vector(at)
        if occ:
            o["occ"] = True
        return o

    def box(self, c, size, color, name="block", parent=None, occ=False):
        x, y, z = (s / 2 for s in size)
        v = [Vector((i * x, j * y, k * z)) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
        f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        return self.mesh(name, v, f, color, c, parent, occ)

    def cyl(self, c, r, h, color, r2=None, name="cyl", seg=14, occ=False):
        r2 = r if r2 is None else r2
        v = [Vector((math.cos(2 * math.pi * i / seg) * rr, math.sin(2 * math.pi * i / seg) * rr, z)) for z, rr in ((0, r), (h, r2)) for i in range(seg)]
        f = [(i, (i + 1) % seg, (i + 1) % seg + seg, i + seg) for i in range(seg)] + [tuple(reversed(range(seg))), tuple(range(seg, 2 * seg))]
        return self.mesh(name, v, f, color, c, None, occ)

    def ball(self, c, rx, ry, rz, color, name="ball", occ=False):
        seg, rings = 14, 8
        v = []
        for i in range(rings + 1):
            p = math.pi * i / rings - math.pi / 2
            for j in range(seg):
                a = 2 * math.pi * j / seg
                v.append(Vector((rx * math.cos(p) * math.cos(a), ry * math.cos(p) * math.sin(a), rz * math.sin(p))))
        f = [(i * seg + j, i * seg + (j + 1) % seg, (i + 1) * seg + (j + 1) % seg, (i + 1) * seg + j) for i in range(rings) for j in range(seg)]
        return self.mesh(name, v, f, color, c, None, occ)

    def feature(self, kind, x, y):
        if kind == "tree":
            self.cyl((x, y, 0), 0.2, 1.6, "#6b4a2e", name="tree_trunk", occ=True)
            self.ball((x, y, 2.5), 1.3, 1.3, 1.2, "#3f7a3a", "tree_top", occ=True)
        elif kind == "palm":
            self.cyl((x, y, 0), 0.2, 3.4, "#8a6a40", r2=0.12, name="palm", occ=True)
            for i in range(6):
                a = i * 1.047
                leaf = self.ball((x + math.cos(a) * 0.85, y + math.sin(a) * 0.85, 3.35), 0.95, 0.24, 0.07, "#3f8a3a", "leaf")
                leaf.rotation_euler = (0, 0.3, a)
        elif kind == "bush":
            self.ball((x, y, 0.35), 0.7, 0.7, 0.5, "#4f7f38", "bush")
        elif kind == "well":
            self.cyl((x, y, 0), 0.8, 0.8, "#8d857a", name="well")
            for dx in (-0.75, 0.75):
                self.box((x + dx, y, 1.2), (0.1, 0.1, 1.6), "#5a3a20", "post")
            self.box((x, y, 2.05), (1.8, 1.0, 0.12), "#8a3b2b", "wellroof")
        elif kind == "stall":
            self.box((x, y, 0.5), (2.0, 0.9, 1.0), "#7a4e2c", "counter")
            for dx in (-0.95, 0.95):
                self.box((x + dx, y + 0.4, 1.2), (0.09, 0.09, 2.4), "#5a3a20", "post")
            self.box((x, y + 0.1, 2.45), (2.3, 1.4, 0.1), "#b8433a", "awning")
            for i in range(5):
                self.ball((x - 0.7 + 0.35 * i, y - 0.1, 1.12), 0.15, 0.15, 0.13, ("#d8892b", "#9fb43a", "#b8323a")[i % 3], "fruit")
        elif kind == "tent":
            self.cyl((x, y, 0), 1.6, 2.2, "#c9b08a", r2=0.05, name="tent")
        elif kind == "water":
            self.cyl((x, y, 0), 2.4, 0.04, "#3f86b8", name="water", seg=28)
        elif kind == "mountain":
            self.cyl((x, y + 20, 0), 11, 9, "#8c8579", r2=0.3, name="mountain", seg=9)
        elif kind == "fire":
            self.cyl((x, y, 0), 0.4, 0.7, "#f08a24", r2=0.02, name="flame", seg=9)
        else:
            self.ball((x, y, 0.2), 0.7, 0.5, 0.35, "#8a8276", "rock")

    def house(self):
        wall, trim = "#e0c08c", "#a8784c"
        self.box((0, 3.0, 1.5), (6, 5, 3.0), wall, "house")
        self.box((0, 3.0, 3.04), (6.2, 5.2, 0.1), trim, "roof")
        self.box((0, 5.45, 3.25), (6.2, 0.25, 0.35), trim, "parapet")
        self.box((-3.0, 3.0, 3.25), (0.25, 5.2, 0.35), trim, "parapet")
        for x in (-2.1, 2.1):
            self.box((x, 0.47, 1.7), (0.8, 0.06, 0.9), "#2c3a4a", "window")
        self.box((0, 0.48, 1.08), (1.35, 0.04, 2.16), "#1c140e", "doorway")
        self.hinge = bpy.data.objects.new("hinge", None)
        self.coll.objects.link(self.hinge)
        self.hinge.location = self.o + Vector((-0.65, 0.4, 0))
        self.box((0.65, 0, 1.06), (1.3, 0.1, 2.12), "#6b4226", "door", parent=self.hinge)
        self.box((1.1, -0.08, 1.05), (0.1, 0.06, 0.1), "#d8b040", "knob", parent=self.hinge)
        for i in range(12):
            h = 3.0 * (i + 1) / 12
            self.box((3.7, -1.0 + 4.5 * (i + 0.5) / 12, h / 2), (1.4, 0.375, h), "#d3b07c" if i % 2 else "#bd9862", "step")
        self.box((3.7, 4.1, 1.5), (1.4, 1.2, 3.0), "#d3b07c", "landing")
        self.walk += [(-3.0, 3.05, 0.5, 5.5, lambda y: 3.09), (3.0, 4.45, -1.0, 3.5, lambda y: min(3.0, 3.0 * (y + 1.0) / 4.5 + 0.2)),
                      (3.0, 4.45, 3.5, 4.7, lambda y: 3.0)]
        rng = random.Random(3)
        for i in range(60):
            step = i * 12 // 60
            spot = (3.7 + rng.uniform(-0.55, 0.55), -1.0 + 4.5 * (step + rng.random()) / 12, 3.0 * (step + 1) / 12 + 0.03)
            o = self.ball(spot, rng.uniform(0.09, 0.18), rng.uniform(0.07, 0.14), 0.045, "#f4fdff", "soap")
            o.hide_render = o.hide_viewport = True
            self.soap.append(o)

    def room(self):
        self.box((0, 5.0, 1.75), (12.4, 0.3, 3.5), "#d9c2a0", "wall_back")
        for x in (-6.0, 6.0):
            self.box((x, 0.0, 1.75), (0.3, 10.0, 3.5), "#c9ae88", "wall_side", occ=True)
        self.box((1.5, 4.82, 2.0), (1.4, 0.06, 1.1), "#9fd0ee", "window")
        self.box((0, 0.3, 0.01), (5, 3.5, 0.02), "#8e3b3b", "rug")
        self.box((-2.5, 2.4, 0.78), (1.8, 1.0, 0.08), "#7a4e2c", "table")
        for x in (-3.3, -1.7):
            for y in (2.0, 2.8):
                self.box((x, y, 0.38), (0.1, 0.1, 0.76), "#5a3a20", "leg")
        for x, y in ((4.8, 4.2), (4.1, 4.4), (-5.2, 4.2)):
            self.ball((x, y, 0.35), 0.35, 0.35, 0.4, "#a9562f", "pot")

    def frame(self, t, events):
        angle, shown = 0.0, 0.0
        for e in events:
            if e["do"] == "door" and t >= e["t"]:
                u = max(0.0, min(1.0, (t - e["t"]) / e.get("duration", 0.5)))
                angle = 105.0 * u if e["anim"] in ("open", "kick") else 105.0 * (1 - u)
            elif e["do"] == "spread" and t >= e["t"]:
                shown = max(shown, min(1.0, (t - e["t"]) / e.get("duration", 1.5)))
        if self.hinge:
            self.hinge.rotation_euler.z = -math.radians(angle)
        n = int(shown * len(self.soap))
        for i, o in enumerate(reversed(self.soap)):
            o.hide_render = o.hide_viewport = i >= n


def build(ctx, name, spec, origin):
    pl = Place(name, origin)
    rng = random.Random(name)
    kind = spec.get("type") if spec.get("type") in SPOTS else "open"
    pl.box((0, 0, -0.1), (90, 90, 0.2), spec.get("ground", "#c9a96b"), "floor")
    if kind == "house":
        pl.house()
    elif kind == "room":
        pl.room()
    elif kind == "market":
        for x, y in ((-4.5, 3.4), (0, 6.2), (4.5, 3.4)):
            pl.feature("stall", x, y)
        pl.box((0, 10, 1.2), (30, 0.4, 2.4), "#cdae80", "townwall")
    else:
        pl.box((0, 0, 0.005), (40, 2.2, 0.01), "#b39468", "road")
    if kind != "room":
        features = spec.get("features") or ["palm", "rock", "bush"]
        for i in range(14):
            x, y = rng.uniform(-13, 13), rng.uniform(8, 17)
            if rng.random() < 0.35:
                x, y = rng.choice((-1, 1)) * rng.uniform(10, 16), rng.uniform(-2, 11)
            pl.feature(features[i % len(features)], x, y)
    for spot, p in SPOTS[kind].items():
        pl.anchors[name + "_" + spot] = pl.o + Vector(p)

    def height(x, y):
        lx, ly, h = x - pl.o.x, y - pl.o.y, 0.0
        for x0, x1, y0, y1, fz in pl.walk:
            if x0 <= lx <= x1 and y0 <= ly <= y1:
                h = max(h, fz(ly))
        return h
    return pl, height
