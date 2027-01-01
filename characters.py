"""Story characters made on demand: a smooth cartoon body skinned to the Mixamo rig, with a face that feels and talks."""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import props as P

UP = Vector((0, 0, 1))
EMOTIONS = {  # mouth curve, mouth open, brow tilt (+ is angry), brow lift, eye opening
    "neutral": (0.1, 0.0, 0, 0.0, 1.0), "happy": (0.8, 0.12, -4, 0.06, 1.0), "angry": (-0.6, 0.18, 28, -0.07, 0.75),
    "sad": (-0.7, 0.0, -24, 0.02, 0.65), "surprised": (0.0, 0.85, 0, 0.18, 1.35), "scared": (-0.35, 0.55, -22, 0.14, 1.35),
    "sly": (0.5, 0.0, 16, -0.03, 0.5), "laughing": (0.9, 0.7, -6, 0.08, 0.25),
}


def paint(color):
    return P.mat("c_" + color, color, rough=0.8)


def blob(c, rx, ry, rz, keep=None, seg=20, rings=14):
    c = Vector(c)
    v = []
    for i in range(rings + 1):
        phi = math.pi * i / rings - math.pi / 2
        for j in range(seg):
            a = 2 * math.pi * j / seg
            v.append(c + Vector((rx * math.cos(phi) * math.cos(a), ry * math.cos(phi) * math.sin(a), rz * math.sin(phi))))
    f = []
    for i in range(rings):
        for j in range(seg):
            q = (i * seg + j, i * seg + (j + 1) % seg, (i + 1) * seg + (j + 1) % seg, (i + 1) * seg + j)
            if keep is None or keep(sum((v[k] for k in q), Vector()) / 4 - c):
                f.append(q)
    return v, f


def loft(rings, seg=14):
    """rings: [(centre, u, v, ru, rv)] with u x v pointing along the tube."""
    vs, fs = [], []
    for c, u, w, ru, rv in rings:
        for j in range(seg):
            a = 2 * math.pi * j / seg
            vs.append(c + u * (math.cos(a) * ru) + w * (math.sin(a) * rv))
    for k in range(len(rings) - 1):
        for j in range(seg):
            a, b = k * seg + j, k * seg + (j + 1) % seg
            fs.append((a, b, b + seg, a + seg))
    fs.append(tuple(reversed(range(seg))))
    fs.append(tuple(range((len(rings) - 1) * seg, len(rings) * seg)))
    return vs, fs


def tube(a, b, ra, rb, n=6):
    d = (b - a).normalized()
    ref = Vector((0, 1, 0)) if abs(d.y) < 0.9 else Vector((1, 0, 0))
    u = ref.cross(d).normalized()
    w = d.cross(u)
    rings = [(a - d * ra * 0.7, u, w, ra * 0.55, ra * 0.55)]
    for i in range(n + 1):
        r = ra + (rb - ra) * i / n
        rings.append((a.lerp(b, i / n), u, w, r, r))
    rings.append((b + d * rb * 0.7, u, w, rb * 0.55, rb * 0.55))
    return loft(rings)


def joint_weights(a, b, bone, before, after):
    d = b - a

    def weigh(p):
        s = (p - a).dot(d) / max(d.length_squared, 1e-6)
        if s < 0.2 and before:
            x = max(0.0, min(1.0, 0.5 + s * 2.5))
            return {bone: x, before: 1 - x}
        if s > 0.8 and after:
            x = max(0.0, min(1.0, 0.5 + (1 - s) * 2.5))
            return {bone: x, after: 1 - x}
        return {bone: 1.0}
    return weigh


def mouth_geo(R, curve, opening, n=12):
    top, bot = [], []
    for i in range(n + 1):
        s = -1 + 2 * i / n
        x = s * 0.4 * R
        base = -0.46 * R + curve * 0.17 * R * (s * s - 0.4)
        gap = 0.04 * R + opening * 0.36 * R * max(0.0, 1 - s * s)
        for row, z in ((top, base + gap * 0.25), (bot, base - gap * 0.75)):
            depth = 0.95 * R * math.sqrt(max(0.02, 1 - (x / R) ** 2 - (z / (1.02 * R)) ** 2))
            row.append(Vector((x, depth + 0.025 * R, z)))
    return top + bot, [(i, i + 1, n + 2 + i, n + 1 + i) for i in range(n)]


def kids(o):
    out = [o]
    for c in o.children:
        out += kids(c)
    return out


def dress(actor, look):
    bpy.context.view_layer.update()
    arm = actor.arm
    coll = arm.users_collection[0]
    mw = arm.matrix_world.copy()
    for o in [o for o in actor.nodes if o.type == "MESH"]:  # the rig stays, its dummy skin goes
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.delete(bm, geom=bm.faces[:] + bm.edges[:], context="EDGES_FACES")
        bm.to_mesh(o.data)
        bm.free()

    def J(b):
        return mw @ actor.pb[b].bone.head_local

    def name(b):
        return actor.pb[b].name

    f = Vector((math.cos(actor.rest_theta), math.sin(actor.rest_theta), 0))
    r = f.cross(UP).normalized()
    k = actor.height / 1.7
    fat = {"slim": 0.85, "average": 1.0, "heavy": 1.35}.get(look.get("build"), 1.0)
    female = look.get("gender") == "female"
    outfit = look.get("outfit", "tunic")
    skin, top = look.get("skin", "#d9a06f"), look.get("top", "#7a4b9c")
    bottom, shoes = look.get("bottom", "#4a4a55"), look.get("shoes", "#3a261a")
    verts, faces, cols, weights = [], [], [], []

    def add(geo, color, weigh):
        n = len(verts)
        verts.extend(geo[0])
        weights.extend(weigh(p) for p in geo[0])
        faces.extend(tuple(i + n for i in q) for q in geo[1])
        cols.extend([color] * len(geo[1]))

    spine = [("Hips", J("Hips") - UP * 0.07 * k, 0.12, 0.09, fat), ("Hips", J("Hips"), 0.15, 0.11, fat),
             ("Spine", J("Spine"), 0.12 if female else 0.13, 0.095, fat), ("Spine1", J("Spine1"), 0.135, 0.105, fat),
             ("Spine2", J("Spine2"), 0.155 if female else 0.18, 0.115, 1 + (fat - 1) * 0.5),
             ("Spine2", J("Spine2").lerp(J("Neck"), 0.65), 0.14 if female else 0.165, 0.085, 1.0), ("Neck", J("Neck"), 0.05, 0.05, 1.0)]
    geo = loft([(c, r, f, ru * k * m, rv * k * m) for _, c, ru, rv, m in spine])
    n = len(verts)
    verts.extend(geo[0])
    weights.extend({name(spine[i // 14][0]): 1.0} for i in range(len(geo[0])))
    faces.extend(tuple(i + n for i in q) for q in geo[1])
    cols.extend([top] * len(geo[1]))
    head_b = J("Head")
    add(tube(J("Neck"), head_b + UP * 0.03 * k, 0.045 * k, 0.045 * k), skin, lambda p: {name("Neck"): 1.0})
    for s in ("Left", "Right"):
        sh, el, wr = J(s + "Arm"), J(s + "ForeArm"), J(s + "Hand")
        tip = wr + (wr - el).normalized() * 0.09 * k
        add(tube(sh, el, 0.08 * k * fat, 0.057 * k * fat), top, joint_weights(sh, el, name(s + "Arm"), name("Spine2"), name(s + "ForeArm")))
        add(tube(el, wr, 0.057 * k * fat, 0.044 * k), skin if outfit == "vest" else top, joint_weights(el, wr, name(s + "ForeArm"), name(s + "Arm"), name(s + "Hand")))
        add(tube(wr, tip, 0.049 * k, 0.041 * k, 2), skin, lambda p, b=name(s + "Hand"): {b: 1.0})
        hp, kn, an, toe = J(s + "UpLeg"), J(s + "Leg"), J(s + "Foot"), J(s + "ToeBase")
        add(tube(hp, kn, 0.11 * k * fat, 0.08 * k * fat), bottom, joint_weights(hp, kn, name(s + "UpLeg"), name("Hips"), name(s + "Leg")))
        add(tube(kn, an, 0.08 * k * fat, 0.056 * k), bottom, joint_weights(kn, an, name(s + "Leg"), name(s + "UpLeg"), name(s + "Foot")))
        heel = Vector((an.x, an.y, 0.05 * k)) - f * 0.02 * k
        end = Vector((toe.x, toe.y, 0.043 * k)) + f * 0.06 * k
        add(tube(heel, end, 0.066 * k, 0.054 * k, 3), shoes, lambda p, b=name(s + "Foot"): {b: 1.0})
    hem = {"tunic": 0.34, "dress": 0.8, "robe": 0.9}.get(outfit)
    hips = J("Hips")
    if hem:
        low = hips.z * (1 - hem)
        rows = [(J("Spine"), 0.135), (hips, 0.175)]
        for i in range(1, 6):
            rows.append((Vector((hips.x, hips.y, hips.z + (low - hips.z) * i / 5)), 0.175 + 0.09 * i / 5 * (1 if hem > 0.5 else 0.5)))
        geo = loft([(c, f, r, w * k * fat * 0.82, w * k * fat) for c, w in rows], 18)

        def skirt(p):
            d = max(0.0, min(1.0, (hips.z - p.z) / max(hips.z - low, 1e-3)))
            leg = name("LeftUpLeg" if (p - hips).dot(r) < 0 else "RightUpLeg")
            return {name("Hips"): 1 - 0.75 * d, leg: 0.75 * d}
        add((geo[0], geo[1][:-2]), top, skirt)
    if outfit in ("tunic", "robe"):
        waist = J("Spine")
        add(loft([(waist - UP * 0.03 * k, r, f, 0.145 * k * fat, 0.115 * k * fat), (waist + UP * 0.03 * k, r, f, 0.145 * k * fat, 0.115 * k * fat)]), bottom, lambda p: {name("Spine"): 1.0})
    me = bpy.data.meshes.new(actor.id + "_body")
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    palette = sorted(set(cols))
    for c in palette:
        me.materials.append(paint(c))
    for poly, c in zip(me.polygons, cols):
        poly.material_index = palette.index(c)
        poly.use_smooth = True
    body = bpy.data.objects.new(actor.id + "_body", me)
    coll.objects.link(body)
    groups = {}
    for i, ws in enumerate(weights):
        for bone, w in ws.items():
            if w > 0.001:
                if bone not in groups:
                    groups[bone] = body.vertex_groups.new(name=bone)
                groups[bone].add([i], w, "REPLACE")
    body.parent = arm
    body.matrix_parent_inverse = mw.inverted()
    body.modifiers.new("rig", "ARMATURE").object = arm

    R = 0.17 * k * (1.12 if look.get("age") == "child" else 1.0)
    head = bpy.data.objects.new(actor.id + "_head", None)
    coll.objects.link(head)
    pb = actor.pb["Head"]
    bone = mw @ pb.matrix @ Matrix.Translation((0, pb.length, 0))
    head.parent, head.parent_type, head.parent_bone = arm, "BONE", pb.name
    head.matrix_parent_inverse = bone.inverted()
    m = Matrix((r, f, UP)).transposed().to_4x4()
    m.translation = head_b + UP * R * 0.8
    head.matrix_basis = m

    def put(geo, color, loc=(0, 0, 0)):
        data = bpy.data.meshes.new(actor.id + "_bit")
        data.from_pydata([tuple(v) for v in geo[0]], [], geo[1])
        data.update()
        for poly in data.polygons:
            poly.use_smooth = True
        data.materials.append(paint(color))
        o = bpy.data.objects.new(actor.id + "_bit", data)
        coll.objects.link(o)
        o.parent = head
        o.location = loc
        return o

    hair, hat, beard = look.get("hair", "short"), look.get("headwear", "none"), look.get("beard", "none")
    hc, hcol = look.get("hair_color", "#2a1a10"), look.get("headwear_color", "#b03030")
    put(blob((0, 0, 0), R, R * 0.95, R * 1.02), skin)
    eyes, brows = [], []
    for side in (-1, 1):
        put(blob((side * R * 0.98, 0, -0.05 * R), 0.14 * R, 0.1 * R, 0.2 * R, seg=10, rings=8), skin)
        eyes.append(put(blob((0, 0, 0), 0.22 * R, 0.1 * R, 0.24 * R), "#f7f3ec", (side * 0.37 * R, 0.87 * R, 0.08 * R)))
        eyes.append(put(blob((0, 0, 0), 0.105 * R, 0.05 * R, 0.12 * R), "#1a1210", (side * 0.35 * R, 0.965 * R, 0.06 * R)))
        brows.append(put(blob((0, 0, 0), 0.23 * R, 0.07 * R, 0.06 * R, seg=10, rings=6), "#2a1a10", (side * 0.37 * R, 0.93 * R, 0.4 * R)))
    put(blob((0, 0.97 * R, -0.14 * R), 0.09 * R, 0.11 * R, 0.1 * R, seg=10, rings=8), skin)
    mouth = put(mouth_geo(R, 0.1, 0.0), "#6b1f1f")
    if hair != "none" and hat != "scarf":
        low = -0.9 if hair == "long" else -0.35
        put(blob((0, 0, 0), R * 1.07, R * 1.05, R * 1.1, lambda p: p.z > R * 0.55 or (p.y < -R * 0.2 and p.z > R * low), 24, 18), hc)
        if hair == "long":
            put(tube(Vector((0, -0.65 * R, -0.3 * R)), Vector((0, -0.6 * R, -1.7 * R)), 0.65 * R, 0.4 * R, 4), hc)
        if hair == "bun":
            put(blob((0, -0.75 * R, 0.85 * R), 0.42 * R, 0.42 * R, 0.42 * R), hc)
    if hat == "turban":
        put(blob((0, -0.06 * R, 0.65 * R), 1.14 * R, 1.1 * R, 0.72 * R, lambda p: p.z > -0.1 * R), hcol)
        put(blob((0, -0.03 * R, 0.63 * R), 1.2 * R, 1.16 * R, 0.2 * R), hcol)
        put(blob((0, 1.08 * R, 0.72 * R), 0.13 * R, 0.1 * R, 0.13 * R), "#e8c24a")
    elif hat == "scarf":
        put(blob((0, -0.04 * R, 0), 1.15 * R, 1.14 * R, 1.17 * R, lambda p: not (p.y > 0.3 * R and p.z < 0.62 * R and abs(p.x) < 0.9 * R), 28, 20), hcol)
        put(tube(Vector((0, -0.65 * R, -0.5 * R)), Vector((0, -0.7 * R, -1.6 * R)), 0.7 * R, 0.45 * R, 3), hcol)
    elif hat == "hat":
        put(blob((0, 0, 0.68 * R), 1.55 * R, 1.55 * R, 0.09 * R), hcol)
        put(blob((0, 0, 0.8 * R), 0.9 * R, 0.88 * R, 0.6 * R, lambda p: p.z > -0.05 * R), hcol)
    elif hat == "cap":
        put(tube(Vector((0, -0.05 * R, 0.8 * R)), Vector((0, -0.35 * R, 1.85 * R)), 0.72 * R, 0.08 * R, 4), hcol)
    if beard != "none":
        put(blob((0, 0, 0), 1.04 * R, 1.02 * R, 1.07 * R, lambda p: p.z < -0.62 * R and p.y > -0.15 * R, 28, 22), hc)
        if beard == "long":
            put(tube(Vector((0, 0.6 * R, -0.9 * R)), Vector((0, 0.7 * R, -1.8 * R)), 0.4 * R, 0.1 * R, 4), hc)
    actor.face = dict(eyes=eyes, brows=brows, mouth=mouth, R=R, phase=(len(actor.id) * 0.7) % 3.1)
    actor.nodes = kids(actor.root)
    actor.height = head_b.z + 2 * R  # frame shots around the visible head


def animate(actor, mood, previous, blend, talk, t):
    face = getattr(actor, "face", None)
    if not face:
        return
    a, b = EMOTIONS.get(previous, EMOTIONS["neutral"]), EMOTIONS.get(mood, EMOTIONS["neutral"])
    curve, opening, tilt, lift, eye = [a[i] + (b[i] - a[i]) * blend for i in range(5)]
    R = face["R"]
    if (t + face["phase"]) % 3.1 < 0.1:
        eye = 0.1
    for o in face["eyes"]:
        o.scale.z = eye
    for side, o in zip((-1, 1), face["brows"]):
        o.location.z = (0.4 + lift) * R
        o.rotation_euler.y = math.radians(-tilt * side)
    data = face["mouth"].data
    for v, co in zip(data.vertices, mouth_geo(R, curve, min(1.0, opening + talk * 0.65))[0]):
        v.co = co
    data.update()


def perform(actor, t, events, pos, theta, ground):
    """Face, speech and pratfalls for this instant."""
    mood, prev, since, talk = "neutral", "neutral", -9.0, 0.0
    for e in events:
        if e.get("actor") != actor.id or e["t"] > t:
            continue
        if e["do"] == "emotion":
            prev, mood, since = mood, e["name"], e["t"]
        elif e["do"] == "talk":
            i = int((t - e["t"]) * e.get("fps", 12))
            if 0 <= i < len(e["env"]):
                talk = e["env"][i]
    animate(actor, mood, prev, max(0.0, min(1.0, (t - since) / 0.25)), talk, t)
    for e in events:
        if e.get("actor") == actor.id and e["do"] == "slip" and t >= e["t"]:
            u = min(1.0, (t - e["t"]) / 0.7)
            p = pos - Vector((math.cos(theta), math.sin(theta), 0)) * (1.2 * u)
            z = ground(p.x, p.y) + (0.18 + 0.3 * e.get("stack", 0)) * u + 0.45 * math.sin(math.pi * u)
            actor.root.location = Vector((p.x, p.y, z))
            side = Vector((math.sin(theta), -math.cos(theta), 0))
            spin = Matrix.Rotation(math.radians(86) * u * u, 3, side) @ Matrix.Rotation(theta - actor.rest_theta, 3, "Z")
            actor.root.rotation_euler = spin.to_euler()
