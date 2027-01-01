#!/usr/bin/env python3
"""director: shot list (JSON) -> rendered frames. Runs in headless Blender (pip install bpy, Python 3.11).

    python director.py -- --story story.json --lib library --models models --out out --engine preview --size 640x360 --fps 12

Everything is a pure function of time: each frame is evaluated from the shot's staging + events, so any shot can be
rendered alone, in any order, on any machine (restartable and parallel on Kaggle / Actions).
"""
import json
import math
import os
import sys
import time

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import characters as C  # noqa: E402
import props as P  # noqa: E402
import sets as S  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = {"--story": "story.json", "--lib": "library", "--models": "models", "--out": "out", "--engine": "preview", "--size": "640x360",
       "--fps": "12", "--shots": "all", "--samples": "24", "--max-frames": "0"}
for i in range(0, len(argv) - 1, 2):
    opt[argv[i]] = argv[i + 1]
W_PX, H_PX = (int(v) for v in opt["--size"].split("x"))
FPS = float(opt["--fps"])
UP = Vector((0, 0, 1))


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def lerp_angle(a, b, w):
    return a + ((b - a + math.pi) % (2 * math.pi) - math.pi) * w


def fwd(theta):
    return Vector((math.cos(theta), math.sin(theta), 0.0))


def right_of(theta):
    return Vector((math.sin(theta), -math.cos(theta), 0.0))


# ------------------------------------------------------------------------------------------------ clip library
class Library:
    def __init__(self, root):
        self.dir = os.path.join(root, "clips")
        self.cache, self.files = {}, {}
        for fn in sorted(os.listdir(self.dir)):
            if fn.endswith(".json") and "__" in fn:
                fam, name = fn[:-5].split("__", 1)
                self.files[(fam, name)] = os.path.join(self.dir, fn)

    def names(self, family):
        return sorted(n for (f, n) in self.files if f == family)

    def get(self, family, name):
        key = (family, name)
        if key not in self.files:
            raise KeyError(f"clip '{name}' not in library for family '{family}'. available: {self.names(family)}")
        if key not in self.cache:
            c = json.load(open(self.files[key]))
            c["Q"] = [[Quaternion(q) for q in fr] for fr in c["q"]]
            c["LOC"] = [[Vector(v) for v in fr] for fr in c["loc"]] if c.get("loc") else None
            self.cache[key] = c
        return self.cache[key]


def sample_index(clip, t, loop):
    n = clip["frames"]
    f = t * clip["fps"]
    if loop:
        f %= n
        i0 = int(f)
        return i0, (i0 + 1) % n, f - i0
    f = max(0.0, min(f, n - 1.0))
    i0 = int(f)
    return i0, min(i0 + 1, n - 1), f - i0


# ------------------------------------------------------------------------------------------------ actors
NOMINAL_HEIGHT = {"xbot": 1.6, "soldier": 1.57, "michelle": 1.37, "robot": 4.0}
MODEL_FILE = {"xbot": "Xbot.glb", "soldier": "Soldier.glb", "michelle": "Michelle.glb", "robot": "RobotExpressive.glb"}
UPPER_BONES = ("Spine", "Spine1", "Spine2", "Neck", "Head", "LeftShoulder", "RightShoulder", "LeftArm", "RightArm", "LeftForeArm", "RightForeArm")


def descendants(o):
    out = [o]
    for c in o.children:
        out += descendants(c)
    return out


class Actor:
    def __init__(self, spec, lib, ctx):
        self.id, self.lib = spec["id"], lib
        model = spec["model"].lower()
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=os.path.join(opt["--models"], MODEL_FILE[model]), bone_heuristic="TEMPERANCE")
        new = [o for o in bpy.data.objects if o not in before]
        self.arm = next(o for o in new if o.type == "ARMATURE")
        for o in new:
            if o.animation_data:
                o.animation_data_clear()
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        coll = ctx.collection("actors")
        self.root = bpy.data.objects.new("actor_" + self.id, None)
        coll.objects.link(self.root)
        top = self.arm
        while top.parent:
            top = top.parent
        top.parent = self.root
        for o in new:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            coll.objects.link(o)
        self.family = "mixamo" if any(pb.name.startswith("mixamorig") for pb in self.arm.pose.bones) else "robot"
        self.pb = {(pb.name.split(":")[-1] if self.family == "mixamo" else pb.name): pb for pb in self.arm.pose.bones}
        for pb in self.arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
        self.height = float(spec.get("height_m", 1.75))
        self.scale = self.height / NOMINAL_HEIGHT[model]
        self.root.scale = (self.scale,) * 3
        self.nodes = descendants(self.root)
        bpy.context.view_layer.update()
        self.rest_theta = -math.pi / 2
        self.hips_rest_m = 1.0
        if self.family == "mixamo":
            mw = self.arm.matrix_world
            right = (mw @ self.pb["RightArm"].bone.head_local) - (mw @ self.pb["LeftArm"].bone.head_local)
            right.z = 0
            right.normalize()
            f = UP.cross(right)
            self.rest_theta = math.atan2(f.y, f.x)
            self.hips_rest_m = (mw @ self.pb["Hips"].bone.head_local).z - self.root.location.z
        if spec.get("tint"):
            self.tint(spec["tint"], float(spec.get("tint_strength", 1.0)))
        if spec.get("outfit"):
            self.outfit(spec["outfit"])
        if spec.get("look"):
            C.dress(self, spec["look"])
        self.visible = True

    def outfit(self, cols):
        def region(b):
            if "Foot" in b or "Toe" in b:
                return "shoes"
            if "Leg" in b or "Hips" in b:
                return "bottom"
            return "skin" if ("Head" in b or "Neck" in b or "Hand" in b) else "top"
        names = ["skin", "top", "bottom", "shoes"]
        mats = [P.mat("outfit_%s_%s" % (self.id, n), cols.get(n, "#888888"), rough=0.85) for n in names]
        for o in self.nodes:
            if o.type != "MESH" or not o.vertex_groups:
                continue
            o.data.materials.clear()
            for m in mats:
                o.data.materials.append(m)
            groups = [region(g.name.split(":")[-1]) for g in o.vertex_groups]
            vr = [groups[max(v.groups, key=lambda g: g.weight).group] if v.groups else "top" for v in o.data.vertices]
            for poly in o.data.polygons:
                r = [vr[i] for i in poly.vertices]
                poly.material_index = names.index(max(set(r), key=r.count))

    def tint(self, color, k):
        lin = P.srgb(color)
        for o in self.nodes:
            if o.type != "MESH":
                continue
            for i, m in enumerate(o.data.materials):
                if m is None:
                    continue
                m2 = m.copy()
                base = tuple(m.diffuse_color[:3])
                col = tuple(base[j] * (1 - k) + lin[j] * k for j in range(3))
                m2.diffuse_color = (*col, 1.0)
                if m2.use_nodes:
                    b = m2.node_tree.nodes.get("Principled BSDF")
                    if b:
                        b.inputs["Base Color"].default_value = (*col, 1.0)
                o.data.materials[i] = m2

    def set_visible(self, v):
        if v == self.visible:
            return
        self.visible = v
        for o in self.nodes:
            o.hide_render = not v
            o.hide_viewport = not v

    def clip_pose(self, clip, t, loop):
        i0, i1, a = sample_index(clip, t, loop)
        bones = clip["bones"]
        q0, q1 = clip["Q"][i0], clip["Q"][i1]
        quats = {bones[k]: (q0[k].slerp(q1[k], a) if a > 1e-4 else q0[k]) for k in range(len(bones))}
        hips = root = loc = None
        if clip.get("hips_loc") and len(clip["hips_loc"]) > i1:
            h0, h1 = clip["hips_loc"][i0], clip["hips_loc"][i1]
            hips = tuple(h0[k] * (1 - a) + h1[k] * a for k in range(3))
        if clip.get("root"):
            r0, r1 = clip["root"][i0], clip["root"][i1]
            root = tuple(r0[k] * (1 - a) + r1[k] * a for k in range(3))
        if clip.get("LOC"):
            l0, l1 = clip["LOC"][i0], clip["LOC"][i1]
            loc = {bones[k]: l0[k].lerp(l1[k], a) for k in range(len(bones))}
        return quats, hips, root, loc

    def apply(self, base_layers, upper, theta):
        """base_layers: [(clip, local_t, loop, weight)] crossfade chain; upper: (clip, local_t, loop, weight) or None."""
        acc = None
        for clip, t, loop, w in base_layers:
            qd, h, r, l = self.clip_pose(clip, t, loop)
            if acc is None:
                acc = (qd, h, r, l)
            else:
                pq, ph, pr, pl = acc
                qd = {b: (pq[b].slerp(qd[b], w) if b in pq else qd[b]) for b in qd}
                h = tuple(ph[k] * (1 - w) + h[k] * w for k in range(3)) if (ph and h) else (h or ph)
                r = tuple(pr[k] * (1 - w) + r[k] * w for k in range(3)) if (pr and r) else (r or pr)
                acc = (qd, h, r, l or pl)
        quats, hips, root, loc = acc
        if upper:
            clip, t, loop, w = upper
            uq, _, _, _ = self.clip_pose(clip, t, loop)
            for b, q in uq.items():
                if b in UPPER_BONES or b.startswith(("LeftHand", "RightHand")) or self.family == "robot":
                    quats[b] = quats[b].slerp(q, w) if b in quats else q
        for b, q in quats.items():
            pb = self.pb.get(b)
            if pb is not None:
                pb.rotation_quaternion = q
        if self.family == "robot" and loc:
            for b, v in loc.items():
                pb = self.pb.get(b)
                if pb is not None:
                    pb.location = v
        elif hips and "Hips" in self.pb:
            ratio = self.hips_rest_m / max(base_layers[-1][0].get("hips_height", 1.0), 1e-3)
            dw = (right_of(theta) * hips[0] + fwd(theta) * hips[1] + UP * hips[2]) * ratio
            pbh = self.pb["Hips"]
            ra = self.arm.matrix_world.to_3x3()
            rb = pbh.bone.matrix_local.to_3x3().normalized()
            pbh.location = rb.inverted() @ (ra.inverted() @ dw)
        return root


# ------------------------------------------------------------------------------------------------ timelines
GESTURES = {  # bone -> (forward, right, up) direction to aim at; s is a -1..1 oscillator
    "wave": lambda s: {"RightArm": (0.45, 0.6, 0.65), "RightForeArm": (0.2 + 0.55 * s, 0.1, 1.0)},
    "wave_left": lambda s: {"LeftArm": (0.45, -0.6, 0.65), "LeftForeArm": (0.2 + 0.55 * s, -0.1, 1.0)},
    "offer": lambda s: {"RightArm": (0.45, 0.75, -0.3), "RightForeArm": (0.9, 0.5, 0.15 + 0.08 * s)},
    "reach": lambda s: {"Spine": (1.0, 0.0, -0.15), "RightArm": (0.2, 0.1, -1.0), "RightForeArm": (0.2, 0.0, -1.0), "LeftArm": (0.1, -0.2, -1.0), "LeftForeArm": (0.2, -0.1, -1.0)},
    "point": lambda s: {"RightArm": (1.0, 0.15, 0.1), "RightForeArm": (1.0, 0.0, 0.15)},
    "give": lambda s: {"RightArm": (0.8, 0.2, -0.35), "RightForeArm": (1.0, 0.0, 0.05)},
    "kick": lambda s: {"RightUpLeg": (0.9, 0.0, -0.45), "RightLeg": (1.0, 0.0, -0.15), "LeftArm": (0.2, -0.7, -0.4), "RightArm": (-0.3, 0.7, -0.4)},
    "smear": lambda s: {"Spine": (0.75, 0.0, 0.65), "RightArm": (0.65, 0.3 * s, -0.75), "RightForeArm": (0.75, 0.5 * s, -0.6)},
    "carry": lambda s: {"LeftArm": (0.55, -0.3, -0.75), "LeftForeArm": (1.0, 0.1, 0.1), "RightArm": (0.55, 0.3, -0.75), "RightForeArm": (1.0, -0.1, 0.1)},
    "flail": lambda s: {"LeftArm": (0.2, -0.6, 0.75), "RightArm": (0.2, 0.6, 0.75), "LeftForeArm": (0.3, -0.5 * s, 1.0), "RightForeArm": (0.3, 0.5 * s, 1.0),
                        "LeftUpLeg": (0.7, -0.1, -0.7), "RightUpLeg": (0.4, 0.1, -0.9)},
    "pin": lambda s: {"RightArm": (0.45, 0.6, 0.35), "RightForeArm": (-0.15, -0.65, 0.75)},
    "gather": lambda s: {"Spine": (0.55, 0.0, 0.8), "RightArm": (0.5, 0.25, -0.8), "RightForeArm": (0.9, -0.1, -0.2 + 0.4 * s),
                         "LeftArm": (0.5, -0.25, -0.8), "LeftForeArm": (0.9, 0.1, -0.2 - 0.4 * s)},
}


def gesture(actor, name, u, dur, th):
    w = smooth(u / 0.3) * smooth((dur - u) / 0.3)
    for bone, (f, r, z) in GESTURES[name](math.sin(u * 9.0)).items():
        pb = actor.pb.get(bone)
        if pb is None:
            continue
        bpy.context.view_layer.update()
        mw = actor.arm.matrix_world
        cur = (mw.to_3x3() @ (pb.tail - pb.head)).normalized()
        want = (fwd(th) * f + right_of(th) * r + UP * z).normalized()
        dq = Quaternion().slerp(cur.rotation_difference(want), w)
        aq = mw.to_quaternion()
        m = Matrix.Translation(pb.head)
        pb.matrix = m @ (aq.inverted() @ dq @ aq).to_matrix().to_4x4() @ m.inverted() @ pb.matrix


class PathFollower:
    def __init__(self, pts, speed, t0, ground):
        self.pts, self.v, self.t0, self.ground = pts, max(0.05, speed), t0, ground
        self.cum = [0.0]
        for a, b in zip(pts[:-1], pts[1:]):
            self.cum.append(self.cum[-1] + (b - a).length)
        self.L = self.cum[-1]
        self.tr = min(0.5, self.L / self.v / 2) if self.L > 1e-6 else 0.0
        self.T = self.L / self.v + self.tr
        self.t1 = t0 + self.T

    def dist(self, tau):
        v, tr, L = self.v, self.tr, self.L
        if tau <= 0:
            return 0.0
        if tau >= self.T:
            return L
        if tr > 0 and tau < tr:
            return v * tau * tau / (2 * tr)
        if tr > 0 and tau > self.T - tr:
            return L - v * (self.T - tau) ** 2 / (2 * tr)
        return v * (tau - tr / 2)

    def at(self, s):
        s = max(0.0, min(s, self.L))
        for k in range(1, len(self.cum)):
            if s <= self.cum[k] + 1e-9:
                seg = self.cum[k] - self.cum[k - 1]
                w = 0 if seg < 1e-9 else (s - self.cum[k - 1]) / seg
                a, b = self.pts[k - 1], self.pts[k]
                return a.lerp(b, w), math.atan2((b - a).y, (b - a).x)
        a, b = self.pts[-2], self.pts[-1]
        return b.copy(), math.atan2((b - a).y, (b - a).x)

    def state(self, t):
        s = self.dist(t - self.t0)
        p, ang = self.at(s)
        _, ang2 = self.at(min(self.L, s + 0.9))
        return p, lerp_angle(ang, ang2, 0.5)


class Timeline:
    """All time-dependent state of one actor in one shot (position, heading, which clips play)."""

    def __init__(self, actor, st, events, world):
        self.actor, self.world, self.ground = actor, world, world.ground
        self.p0 = world.resolve_point(st.get("at", [0, 0]), st.get("offset"))
        self._h0spec, self._theta0 = st.get("heading", 0), None
        self.segs = [dict(t=0.0, clip=st.get("clip", "idle"), rate=float(st.get("rate", 1.0)), loop=True)]
        self.moves, self.faces, self.uppers, self.follow = [], [], [], None
        self.gestures = []
        pos = self.p0
        for ev in sorted([e for e in events if e.get("actor") == actor.id], key=lambda e: e["t"]):
            do, t = ev["do"], float(ev["t"])
            if do == "move":
                pts = [pos] + [world.resolve_point(x) for x in ev["path"]]
                pf = PathFollower(pts, float(ev.get("speed", 1.4)), t, self.ground)
                self.moves.append(pf)
                pos = pts[-1]
                clip = ev.get("clip") or ("run" if pf.v > 2.6 else "walk")
                if actor.family == "robot":
                    clip = {"walk": "walking", "run": "running"}.get(clip, clip)
                ci = world.lib.get(actor.family, clip)
                rate = max(0.45, min(1.8, pf.v / max(ci.get("speed", 0.0) * actor.height / 1.75, 0.5))) if ci.get("speed", 0) > 0.2 else 1.0
                self.segs.append(dict(t=t, clip=clip, rate=rate, loop=True))
                self.segs.append(dict(t=pf.t1, clip=ev.get("then", "idle" if actor.family == "mixamo" else "standing"), rate=1.0, loop=True))
            elif do == "face":
                self.faces.append((t, ev["target"], float(ev.get("turn_time", 0.6))))
            elif do == "clip":
                if ev.get("layer", "base") == "upper":
                    self.uppers.append(dict(t=t, clip=ev["clip"], dur=float(ev.get("duration", 2.0)), rate=float(ev.get("rate", 1.0))))
                else:
                    self.segs.append(dict(t=t, clip=ev["clip"], rate=float(ev.get("rate", 1.0)), loop=bool(ev.get("loop", True))))
            elif do == "gesture":
                self.gestures.append((t, ev["name"], float(ev.get("duration", 1.5))))
            elif do == "follow":
                self.follow = dict(target=ev["target"], lag=float(ev.get("lag", 1.2)), slot=ev.get("slot", [-2.0, 0.0]), t=t)
        self.segs.sort(key=lambda s: s["t"])
        self.moves.sort(key=lambda m: m.t0)
        self.faces.sort(key=lambda f: f[0])

    @property
    def theta0(self):
        if self._theta0 is None:                  # lazy: 'toward:<other actor>' works whatever the staging order
            self._theta0 = self.world.resolve_heading(self._h0spec, self.p0)
        return self._theta0

    def pos(self, t):
        p = self.p0
        for m in self.moves:
            if t >= m.t1:
                p = m.pts[-1]
            elif t >= m.t0:
                p, _ = m.state(t)
                break
            else:
                break
        return Vector((p.x, p.y, self.ground(p.x, p.y)))

    def heading(self, t):
        events = [("move", m.t0, m) for m in self.moves] + [("face", f[0], f) for f in self.faces]
        events.sort(key=lambda e: e[1])
        h = self.theta0
        for kind, te, obj in events:
            if te > t:
                break
            if kind == "face":
                tgt = self.world.heading_to(obj[1], self.pos(te))
                if t < te + obj[2]:
                    return lerp_angle(h, tgt, smooth((t - te) / obj[2]))
                h = tgt
            else:
                _, a0 = obj.state(te)
                if t < te + 0.4:
                    return lerp_angle(h, a0, smooth((t - te) / 0.4))
                if t <= obj.t1:
                    return obj.state(t)[1]
                h = obj.state(obj.t1)[1]
        return h

    def base_layers(self, t):
        idx = max(i for i, s in enumerate(self.segs) if s["t"] <= t + 1e-9)
        seg, fam = self.segs[idx], self.actor.family
        clip = self.world.lib.get(fam, seg["clip"])
        if idx > 0 and t - seg["t"] < 0.3:
            pv = self.segs[idx - 1]
            pc = self.world.lib.get(fam, pv["clip"])
            return [(pc, (t - pv["t"]) * pv["rate"], pv["loop"], 1.0), (clip, (t - seg["t"]) * seg["rate"], seg["loop"], smooth((t - seg["t"]) / 0.3))]
        return [(clip, (t - seg["t"]) * seg["rate"], seg["loop"], 1.0)]

    def upper_layer(self, t):
        for u in self.uppers:
            if u["t"] - 1e-9 <= t <= u["t"] + u["dur"]:
                clip = self.world.lib.get(self.actor.family, u["clip"])
                w = smooth((t - u["t"]) / 0.3) * smooth((u["t"] + u["dur"] - t) / 0.3)
                return (clip, (t - u["t"]) * u["rate"], False, w)
        return None


# ------------------------------------------------------------------------------------------------ the world of a story
LOOKS = {
    "storybook_dusk": dict(sky="#f1b98a", sun="#ffc07a", energy=3.2, az=-35, el=18),
    "bright_noon": dict(sky="#bcd8f2", sun="#fff3dd", energy=4.2, az=20, el=55),
    "golden_hall": dict(sky="#2a1b10", sun="#ffcf7a", energy=0.0, az=0, el=0, hall=True),
    "overcast": dict(sky="#b9c0c8", sun="#e8edf2", energy=2.0, az=0, el=45),
    "night": dict(sky="#0c1226", sun="#8fb0ff", energy=0.8, az=40, el=35),
}
SETTINGS = {"mountain": dict(gen="mountain", origin=(0, 0, 0)), "treasure_hall": dict(gen="treasure_hall", origin=(300, 0, 0))}


class World:
    SLOT_BONE = {"head": "Head", "right_hand": "RightHand", "left_hand": "LeftHand", "back": "Spine2", "chest": "Spine2"}
    SLOT_ROT = {"head": (-90, 0, 0)}                      # a child of a bone uses the bone's frame (Y runs along the bone)

    def __init__(self, story, lib):
        self.story, self.lib = story, lib
        self.scene = bpy.context.scene
        self.ctx = P.Ctx(self.scene, seed=story.get("seed", 7))
        self.settings, self.anchors, self.grounds = {}, {}, {}
        for name in {sh["setting"] for sh in story["shots"]}:
            places = story.get("places", {})
            if name in places:
                prop, ground = S.build(self.ctx, name, places[name], (600.0 + 120.0 * sorted(places).index(name), 0.0, 0.0))
            else:
                spec = SETTINGS[name]
                prop, ground = P.GENERATORS[spec["gen"]](self.ctx, origin=spec["origin"])
            self.settings[name], self.grounds[name] = prop, ground
            self.anchors.update(prop.anchors)
        self.actors, self.props, self.sheep = {}, {}, {}
        for a in story["assets"]:
            if a["kind"] == "character":
                self.actors[a["id"]] = Actor(a, lib, self.ctx)
            elif a["kind"] == "prop":
                gen = P.GENERATORS.get(a["gen"])
                self.props[a["id"]] = gen(self.ctx, **a.get("params", {})) if gen else P.gen_generic(self.ctx, label=a.get("gen", "object"), **a.get("params", {}))
            elif a["kind"] == "flock":
                self.sheep[a["id"]] = [P.gen_sheep(self.ctx, seed=k) for k in range(int(a.get("count", 6)))]
        self.timelines, self.ground = {}, (lambda x, y: 0.0)
        self.always_on = set()
        for a in story["assets"]:
            if a["kind"] == "character":
                for acc in a.get("accessories", []):
                    key = acc["prop"]
                    pr = self.props.get(key) or P.GENERATORS[key](self.ctx, **acc.get("params", {}))
                    self.props[key] = pr
                    self.attach(pr, self.actors[a["id"]], acc.get("slot", "head"), acc.get("offset", [0, 0, 0]))
                    self.always_on.add((a["id"], key))

    def attach(self, prop, actor, slot, offset, rotation=None):
        arm = actor.arm
        pb = actor.pb.get(self.SLOT_BONE.get(slot, "Head"))
        prop.root.parent, prop.root.parent_type, prop.root.parent_bone = arm, "BONE", pb.name
        prop.root.matrix_parent_inverse = Matrix.Identity(4)
        k = 1.0 / (arm.matrix_world.to_scale()[0] or 1.0)          # bone space is 0.01 * actor scale metres per unit
        prop.root.location = Vector(offset) * k
        rot = rotation if rotation is not None else self.SLOT_ROT.get(slot, (0, 0, 0))
        prop.root.rotation_euler = tuple(math.radians(v) for v in rot)
        prop.root.scale = Vector((1, 1, 1)) * k

    def resolve_point(self, spec, offset=None):
        if isinstance(spec, str):
            if spec not in self.anchors:
                raise KeyError(f"unknown anchor '{spec}'. known: {sorted(self.anchors)}")
            p = self.anchors[spec].copy()
        else:
            p = Vector((spec[0], spec[1], 0.0))
            if len(spec) >= 3 and isinstance(spec[2], str):
                p = self.anchors[spec[2]].copy() + Vector((spec[0], spec[1], 0))
        if offset:
            p += Vector((offset[0], offset[1], 0.0))
        return p

    def resolve_heading(self, spec, p):
        if isinstance(spec, str) and spec.startswith("toward:"):
            return self.heading_to(spec[7:], p)
        return math.radians(float(spec))

    def heading_to(self, target, from_p):
        q = self.timelines[target].p0 if target in self.timelines else self.resolve_point(target)
        d = q - from_p
        return math.atan2(d.y, d.x)


# ------------------------------------------------------------------------------------------------ camera
FRAMING = {"extreme_wide": (24, 7.0, 0.6), "wide": (28, 3.2, 0.6), "medium_wide": (35, 1.6, 0.55),
           "medium": (40, 0.9, 0.7), "close": (50, 0.5, 0.86), "extreme_close": (65, 0.28, 0.9)}
SIDES = {"front": 0, "three_quarter_left": 35, "three_quarter_right": -35, "left": 90, "right": -90, "back": 180,
         "three_quarter_back_left": 145, "three_quarter_back_right": -145}
ANGLES = {"eye": 4, "low": -9, "high": 24, "top": 65, "slightly_high": 12}


def camera_state(spec, t, dur, world, tls, shot_ctx):
    """(location, look_at, lens). Distance is solved so the subject fits the frame."""
    frame = spec.get("framing", "medium")
    lens, vis, frac = FRAMING[frame]
    lens = spec.get("lens", lens)
    tg, two = spec.get("target"), None
    if isinstance(tg, list):
        pts = [tls[x].pos(t) if x in world.actors else world.resolve_point(x) for x in tg]
        size = max(world.actors[x].height for x in tg if x in world.actors)
        tp = sum(pts, Vector()) / len(pts) + Vector((0, 0, 0.45 * size))
        line = pts[-1] - pts[0]
        V = max(max(vis, 1.75) * size, (Vector((line.x, line.y, 0)).length * 1.3 + 1.2) * H_PX / W_PX)
        V = max(V, max(q.z for q in pts) - min(q.z for q in pts) + 2.6 * size)
        th = two = math.atan2(line.y, line.x)
    elif tg in world.actors:
        size = world.actors[tg].height
        tp = tls[tg].pos(t) + Vector((0, 0, spec.get("look_height", frac) * size))
        th, V = tls[tg].heading(t), vis * size
    elif tg in world.props:
        pr = world.props[tg]
        size = max(pr.height, 0.2)
        tp = pr.root.matrix_world.translation.copy() + Vector((0, 0, 0.6 * size))
        th, V = math.radians(spec.get("world_heading", 0)), size * max(vis * 3.5, 1.5)
    else:
        size = 1.8
        tp = world.resolve_point(tg or "hall_center") + Vector((0, 0, 1.2))
        th, V = math.radians(spec.get("world_heading", 0)), vis * size
    dist = V * lens / (36 * H_PX / W_PX) * spec.get("distance_scale", 1.0)
    az = math.radians(SIDES.get(spec.get("side", "three_quarter_left"), 35))
    el = math.radians(ANGLES.get(spec.get("angle", "eye"), 4))
    u = smooth(t / max(dur, 1e-6))
    move, shake = spec.get("move", "static"), spec.get("shake", 0.0)
    if move == "dolly_in":
        dist *= 1 - 0.40 * u
    elif move == "dolly_out":
        dist *= 1 + 0.55 * u
    elif move == "push_in_slow":
        dist *= 1 - 0.14 * u
    elif move == "orbit_left":
        az += math.radians(75) * u
    elif move == "orbit_right":
        az -= math.radians(75) * u
    elif move == "crane_up":
        el += math.radians(26) * u
        dist *= 1 + 0.25 * u
    elif move == "crane_down":
        el -= math.radians(16) * u
    elif move == "handheld":
        shake = max(shake, 0.12)
    base = th + az if two is None else two - math.pi / 2 + az * 0.5
    if "azimuth" in spec:
        base = math.radians(spec["azimuth"])
    loc = tp + Vector((math.cos(base) * math.cos(el), math.sin(base) * math.cos(el), math.sin(el))) * dist
    for ev in shot_ctx.get("shakes", []):
        if ev["t"] <= t <= ev["t"] + ev["duration"]:
            shake = max(shake, ev["amount"] * (1 - (t - ev["t"]) / ev["duration"]))
    if shake > 0:
        n = lambda f, ph: math.sin(t * f + ph) + 0.5 * math.sin(t * f * 2.3 + ph * 1.7)
        loc += Vector((n(11, 0.3), n(13, 1.1), n(9, 2.1))) * shake * 0.06
        tp = tp + Vector((n(7, 0.7), n(8, 1.9), n(6, 2.9))) * shake * 0.05
    loc.z = max(loc.z, world.ground(loc.x, loc.y) + min(0.6, 0.3 + size * 0.2))
    for _ in range(25):
        if all(q.z > world.ground(q.x, q.y) + 0.08 for q in (loc.lerp(tp, k / 8) for k in range(7))):
            break
        loc.z += 0.2
    return loc, tp, lens


class Occluders:
    """Static scenery that may stand between camera and subject (trees, rocks, walls). Each frame anything whose box crosses
    the camera->subject line (or contains the camera) is hidden for that frame."""

    def __init__(self):
        self.items = []
        bpy.context.view_layer.update()
        for o in bpy.data.objects:
            if o.get("occ"):
                cs = [o.matrix_world @ Vector(c) for c in o.bound_box]
                self.items.append((o, Vector((min(c.x for c in cs), min(c.y for c in cs), min(c.z for c in cs))),
                                   Vector((max(c.x for c in cs), max(c.y for c in cs), max(c.z for c in cs)))))

    @staticmethod
    def hit(a, b, lo, hi, pad):
        d, t0, t1 = b - a, 0.0, 1.0
        for k in range(3):
            l, h = lo[k] - pad, hi[k] + pad
            if abs(d[k]) < 1e-9:
                if a[k] < l or a[k] > h:
                    return False
            else:
                u0, u1 = (l - a[k]) / d[k], (h - a[k]) / d[k]
                if u0 > u1:
                    u0, u1 = u1, u0
                t0, t1 = max(t0, u0), min(t1, u1)
                if t0 > t1:
                    return False
        return True

    def clear(self, cam, target, preview):
        def key(o):
            if o.name.startswith(('trunk', 'pine', 'column', 'capital')):
                return (round(o.location.x, 1), round(o.location.y, 1))
            return o.name
        hidden = {}
        for o, lo, hi in self.items:
            near = math.sqrt(sum(max(lo[k] - cam[k], 0.0, cam[k] - hi[k]) ** 2 for k in range(3)))
            h = self.hit(cam, target, lo, hi, 0.5) or (near < 2.5 and o.name.startswith(('trunk', 'pine', 'boulder'))) or bool(preview and o.get('ceiling'))
            hidden[key(o)] = hidden.get(key(o), False) or bool(h)
        for o, lo, hi in self.items:
            h = hidden[key(o)]
            if o.hide_render != h:
                o.hide_render = h
                o.hide_viewport = h


def setup_render(look_name):
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = W_PX, H_PX
    sc.render.fps = int(FPS)
    look = LOOKS.get(look_name, LOOKS["storybook_dusk"])
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = 0.9 if look.get("hall") else 0.35
    if sc.world is None:
        sc.world = bpy.data.worlds.new("W")
    sc.world.use_nodes = True
    lin = P.srgb(look["sky"])
    sc.world.color = lin
    bgn = sc.world.node_tree.nodes.get("Background")
    if bgn:
        bgn.inputs["Color"].default_value = (*lin, 1.0)
        bgn.inputs["Strength"].default_value = 1.0
    if opt["--engine"] == "preview":
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.display.render_aa = "5"
        sh = sc.display.shading
        sh.light, sh.color_type, sh.use_world_space_lighting, sh.studio_light = "STUDIO", "MATERIAL", True, "outdoor.sl"
        sh.show_shadows, sh.shadow_intensity = True, 0.5
        sh.show_object_outline, sh.object_outline_color = True, (0.06, 0.05, 0.05)
        sh.background_type, sh.show_cavity = "WORLD", True
    else:
        sc.render.engine = "CYCLES"
        sc.cycles.samples, sc.cycles.use_denoising = int(opt["--samples"]), True
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = "CUDA"
            prefs.get_devices()
            for d in prefs.devices:
                d.use = True
            sc.cycles.device = "GPU"
        except Exception:
            sc.cycles.device = "CPU"
        items = [i.identifier for i in sc.view_settings.bl_rna.properties["view_transform"].enum_items]
        sc.view_settings.view_transform = "AgX" if "AgX" in items else "Filmic"
    for o in [o for o in bpy.data.objects if o.name.startswith("LIGHT_")]:
        bpy.data.objects.remove(o)
    if look["energy"] > 0:
        ld = bpy.data.lights.new("LIGHT_sun", "SUN")
        ld.energy, ld.color = look["energy"], P.srgb(look["sun"])
        lo = bpy.data.objects.new("LIGHT_sun", ld)
        sc.collection.objects.link(lo)
        lo.rotation_euler = (math.radians(90 - look["el"]), 0, math.radians(look["az"]))
    if look.get("hall"):
        for k, (x, y, z) in enumerate(((0, 4, 5.5), (-5, 8, 3), (5, 8, 3), (0, -6, 4))):
            ld = bpy.data.lights.new("LIGHT_p%d" % k, "POINT")
            ld.energy, ld.color, ld.shadow_soft_size = 2200, P.srgb("#ffc36b"), 0.6
            lo = bpy.data.objects.new("LIGHT_p%d" % k, ld)
            sc.collection.objects.link(lo)
            lo.location = (300 + x, y, z)


def main():
    story = json.load(open(opt["--story"]))
    lib = Library(opt["--lib"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    world = World(story, lib)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.sensor_width = 36
    os.makedirs(opt["--out"], exist_ok=True)
    occ = Occluders()
    wanted = None if opt["--shots"] == "all" else set(opt["--shots"].split(","))
    report = {"missing_assets": world.ctx.missing, "shots": {}}
    for shot in story["shots"]:
        if wanted and shot["id"] not in wanted:
            continue
        setting = shot["setting"]
        for name, prop in world.settings.items():
            prop.root.hide_render = name != setting
            for c in bpy.data.collections:
                if c.name == "env_" + {"mountain": "mountain", "treasure_hall": "hall"}.get(name, name):
                    c.hide_render = name != setting
        world.ground = world.grounds[setting]
        setup_render(shot.get("look", "storybook_dusk"))
        place = story.get("places", {}).get(setting)
        if place:
            sc.display.light_direction = (0.35, -0.5, 0.8)
            lin = P.srgb(place.get("sky", "#bcd8f2"))
            sc.world.color = lin
            bg = sc.world.node_tree.nodes.get("Background")
            if bg:
                bg.inputs["Color"].default_value = (*lin, 1.0)
        world.timelines = {}
        staged = {s["actor"]: s for s in shot.get("staging", []) if "actor" in s}
        for a in world.actors.values():
            a.set_visible(a.id in staged)
        for aid, st in staged.items():
            if aid in world.actors:
                world.timelines[aid] = Timeline(world.actors[aid], st, shot.get("events", []), world)
        placed = {s["prop"]: s for s in shot.get("staging", []) if "prop" in s}
        for pid, pr in world.props.items():
            on = pid in placed or any((aid, pid) in world.always_on for aid in staged)
            for o in descendants(pr.root):
                o.hide_render = not on
        for pid, s in placed.items():
            pr = world.props[pid]
            if pr.root.parent_type != "BONE":
                if pr.root.parent is not None and pr.root.parent_type == "OBJECT":
                    pr.root.parent = None                      # detached again for this shot (a shot is stateless)
                p = world.resolve_point(s.get("at", [0, 0]), s.get("offset"))
                pr.root.location = Vector((p.x, p.y, world.ground(p.x, p.y)))
                pr.root.rotation_euler = (0, 0, math.radians(s.get("heading", 0)))
                pr.root.scale = Vector((s.get("scale", 1.0),) * 3)
        flocks = {}
        for fid, sheeps in world.sheep.items():
            for sh in sheeps:
                for o in descendants(sh.root):
                    o.hide_render = fid not in staged
            if fid in staged:
                leader = next((e for e in shot.get("events", []) if e.get("actor") == fid and e.get("do") == "follow"), None)
                flocks[fid] = (leader, world.resolve_point(staged[fid].get("at", [0, 0])))
        dur = float(shot["duration"])
        n = max(1, int(round(dur * FPS)))
        if int(opt["--max-frames"]):
            n = min(n, int(opt["--max-frames"]))
        d = os.path.join(opt["--out"], shot["id"])
        os.makedirs(d, exist_ok=True)
        t_start = time.time()
        shot_ctx = {"shakes": [dict(t=float(e["t"]), duration=float(e.get("duration", 0.4)), amount=float(e.get("amount", 0.6)))
                               for e in shot.get("events", []) if e.get("do") == "camera_shake"]}
        events = sorted(shot.get("events", []), key=lambda e: e["t"])
        for f in range(n):
            t = f / FPS
            for aid, tl in world.timelines.items():
                actor = world.actors[aid]
                p, th = tl.pos(t), tl.heading(t)
                actor.root.location = p
                actor.root.rotation_euler = (0, 0, th - actor.rest_theta)
                bpy.context.view_layer.update()
                root = actor.apply(tl.base_layers(t), tl.upper_layer(t), th)
                for g0, gname, gdur in tl.gestures:
                    if g0 <= t <= g0 + gdur:
                        gesture(actor, gname, t - g0, gdur, th)
                if root:
                    actor.root.location = p + Vector((0, 0, root[2]))
                C.perform(actor, t, events, p, th, world.ground)
            if place:
                world.settings[setting].frame(t, events)
            for fid, (leader, p0) in flocks.items():
                for k, sh in enumerate(world.sheep[fid]):
                    if leader and leader["target"] in world.timelines:
                        tl = world.timelines[leader["target"]]
                        tt = max(0.0, t - (float(leader.get("lag", 1.5)) + 0.28 * k))
                        row, col = divmod(k, 3)
                        slot = (-1.8 - 1.7 * row - 0.25 * (k % 2), (col - 1) * 1.35 + 0.15 * math.sin(k * 2.1))
                        th = tl.heading(tt)
                        p = tl.pos(tt) + fwd(th) * slot[0] + right_of(th) * slot[1]
                        th2 = tl.heading(tt + 0.15)
                        pn = tl.pos(tt + 0.15) + fwd(th2) * slot[0] + right_of(th2) * slot[1]
                        hd = math.atan2((pn - p).y, (pn - p).x) if (pn - p).length > 1e-3 else th
                        speed = (pn - p).length / 0.15
                    else:
                        ang = k * 2.4
                        p = p0 + Vector((math.cos(ang) * (0.8 + 0.5 * (k % 3)), math.sin(ang) * (0.8 + 0.5 * (k % 3)), 0))
                        hd, speed = ang, 0.0
                    sh.root.location = Vector((p.x, p.y, world.ground(p.x, p.y)))
                    sh.root.rotation_euler = (0, 0, hd)
                    sh.update(t, {"speed": speed, "graze": speed < 0.1})
            slam = {e["prop"] for e in events if e["do"] == "prop_anim" and e.get("anim") == "door_slam"}
            for ev in events:
                do, te = ev["do"], float(ev["t"])
                if do == "attach" and t >= te:
                    pr = world.props[ev["prop"]]
                    for o in descendants(pr.root):
                        o.hide_render = o.hide_viewport = False
                    if ev.get("to_prop"):
                        tgt = world.props[ev["to_prop"]]
                        pr.root.parent, pr.root.parent_type = tgt.root, "OBJECT"
                        pr.root.matrix_parent_inverse = Matrix.Identity(4)
                        pr.root.location = Vector(ev.get("offset", [0, 0, 0]))
                        pr.root.rotation_euler = tuple(math.radians(v) for v in ev.get("rotation", [0, 0, 0]))
                        pr.root.scale = Vector((1, 1, 1)) * float(ev.get("scale", 1.0))
                    else:
                        world.attach(pr, world.actors[ev["actor"]], ev.get("slot", "head"), ev.get("offset", [0, 0, 0]), ev.get("rotation"))
                elif do == "prop_anim":
                    pr, kind, dd = world.props[ev["prop"]], ev["anim"], float(ev.get("duration", 1.0))
                    if kind == "door_slam":
                        u = max(0.0, min(1.0, (t - te) / dd))
                        pr.update(t, {"angle": 90.0 * (1 - u ** 3) if t >= te else 90.0})
                    elif kind == "fall" and t >= te:
                        if "_p0" not in ev:
                            bpy.context.view_layer.update()
                            wp = pr.root.matrix_world.translation.copy()
                            ev["_s0"] = pr.root.matrix_world.to_scale()[0]
                            pr.root.parent = None
                            pr.root.matrix_world = Matrix.Translation(wp)
                            pr.root.scale = Vector((1, 1, 1))
                            ev["_p0"] = wp
                        pr.root.parent = None
                        pr.root.scale = Vector((1, 1, 1)) * (ev["_s0"] + (1 - ev["_s0"]) * min(1.0, (t - te) / dd))
                        p0, dt = ev["_p0"], t - te
                        g = world.ground(p0.x, p0.y) + 0.02
                        z = max(g, p0.z - 0.5 * 9.8 * dt * dt)
                        pr.root.location = Vector((p0.x + 0.15 * min(dt, 0.6), p0.y, z))
                        pr.root.rotation_euler = (dt * 4.0, dt * 2.0, 0) if z > g + 0.03 else (1.4, 0.3, 0)
                elif do == "appear" and ev.get("actor") in world.actors:
                    a = world.actors[ev["actor"]]
                    u = (t - te) / float(ev.get("duration", 0.6))
                    a.root.scale = Vector((1, 1, 1)) * a.scale * max(0.001, (1 + 0.12 * math.sin(max(0.0, min(u, 1)) * math.pi)) * smooth(max(u, 0.0)))
            for pid, pr in world.props.items():
                if pr.update and pid not in slam:
                    pr.update(t, {})
            bpy.context.view_layer.update()
            loc, look_at, lens = camera_state(shot["camera"], t, dur, world, world.timelines, shot_ctx)
            cam.location = loc
            cam.data.lens = shot["camera"].get("lens", lens)
            cam.rotation_euler = (look_at - loc).to_track_quat("-Z", "Y").to_euler()
            occ.clear(loc, look_at, opt["--engine"] == "preview")
            bpy.context.view_layer.update()
            sc.render.filepath = os.path.join(d, f"f_{f:04d}.png")
            if f % 4 == 0:
                from bpy_extras.object_utils import world_to_camera_view
                bpy.context.view_layer.update()
                rec = report.setdefault("checks", {}).setdefault(shot["id"], {})
                for aid in world.timelines:
                    if aid not in world.actors:
                        continue
                    a = world.actors[aid]
                    v = world_to_camera_view(bpy.context.scene, bpy.context.scene.camera, a.root.matrix_world.translation + Vector((0, 0, 0.6 * a.height)))
                    c = rec.setdefault(aid, [0, 0])
                    c[0] += 0 if (0 < v.x < 1 and 0 < v.y < 1 and v.z > 0) else 1
                    c[1] += 1
            bpy.ops.render.render(write_still=True)
        report["shots"][shot["id"]] = {"frames": n, "seconds_to_render": round(time.time() - t_start, 1)}
        print(f"shot {shot['id']}: {n} frames in {time.time() - t_start:.0f}s", flush=True)
    json.dump(report, open(os.path.join(opt["--out"], "report.json"), "w"), indent=1, default=str)
    print("done")


main()
