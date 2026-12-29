def sub(s, old, new):
    assert s.count(old) == 1, (old[:70], s.count(old))
    return s.replace(old, new)


def cut(s, a, b, new):
    i, j = s.index(a), s.index(b)
    assert i < j, a
    return s[:i] + new + s[j:]


d = open('director.py').read()
d = cut(d, 'FRAMING = {', 'SIDES = {', r'''FRAMING = {"extreme_wide": (24, 7.0, 0.6), "wide": (28, 3.2, 0.6), "medium_wide": (35, 1.6, 0.55),
           "medium": (40, 0.9, 0.7), "close": (50, 0.5, 0.86), "extreme_close": (65, 0.28, 0.9)}
''')
d = cut(d, '    """(location, look_at, lens)', '    az = math.radians(SIDES.get(', r'''    """(location, look_at, lens). Distance is solved so the subject fits the frame."""
    frame = spec.get("framing", "medium")
    lens, vis, frac = FRAMING[frame]
    lens = spec.get("lens", lens)
    tg, two = spec.get("target"), None
    if isinstance(tg, list):
        pts = [tls[x].pos(t) if x in world.actors else world.resolve_point(x) for x in tg]
        size = max(world.actors[x].height for x in tg if x in world.actors)
        tp = sum(pts, Vector()) / len(pts) + Vector((0, 0, 0.55 * size))
        line = pts[-1] - pts[0]
        V = max(max(vis, 1.45) * size, (Vector((line.x, line.y, 0)).length * 1.3 + 1.2) * H_PX / W_PX)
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
''')
d = sub(d, 'base = th + az', 'base = th + az if two is None else two - math.pi / 2 + az * 0.5')
d = sub(d, '    loc.z = max(loc.z, world.ground(loc.x, loc.y) + 0.45)', r'''    loc.z = max(loc.z, world.ground(loc.x, loc.y) + min(0.6, 0.3 + size * 0.2))
    for _ in range(25):
        if all(q.z > world.ground(q.x, q.y) + 0.08 for q in (loc.lerp(tp, k / 8) for k in range(7))):
            break
        loc.z += 0.2''')
d = cut(d, '    def clear(self, cam, target, preview):', 'def setup_render(', r'''    def clear(self, cam, target, preview):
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


''')
d = sub(d, 'class PathFollower:', r'''GESTURES = {  # bone -> (forward, right, up) direction to aim at; s is a -1..1 oscillator
    "wave": lambda s: {"RightArm": (0.2, 0.9, 0.35), "RightForeArm": (0.55 * s, 0.1, 1.0)},
    "offer": lambda s: {"RightArm": (0.45, 0.75, -0.3), "RightForeArm": (0.9, 0.5, 0.15 + 0.08 * s)},
    "reach": lambda s: {"Spine": (0.8, 0.0, 0.6), "RightArm": (0.6, 0.15, -0.8), "RightForeArm": (0.7, 0.0, -0.7)},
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


class PathFollower:''')
d = sub(d, '    def tint(self, color, k):', r'''    def outfit(self, cols):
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

    def tint(self, color, k):''')
d = sub(d, '            self.tint(spec["tint"], float(spec.get("tint_strength", 1.0)))', r'''            self.tint(spec["tint"], float(spec.get("tint_strength", 1.0)))
        if spec.get("outfit"):
            self.outfit(spec["outfit"])''')
d = sub(d, 'self.follow = [], [], [], None', r'''self.follow = [], [], [], None
        self.gestures = []''')
d = sub(d, '            elif do == "follow":', r'''            elif do == "gesture":
                self.gestures.append((t, ev["name"], float(ev.get("duration", 1.5))))
            elif do == "follow":''')
d = sub(d, '                root = actor.apply(tl.base_layers(t), tl.upper_layer(t), th)', r'''                root = actor.apply(tl.base_layers(t), tl.upper_layer(t), th)
                for g0, gname, gdur in tl.gestures:
                    if g0 <= t <= g0 + gdur:
                        gesture(actor, gname, t - g0, gdur, th)''')
d = sub(d, 'slot = (-1.6 - 1.15 * row - 0.2 * (k % 2), (col - 1) * 1.25 + 0.25 * math.sin(k * 2.1))', 'slot = (-1.8 - 1.7 * row - 0.25 * (k % 2), (col - 1) * 1.35 + 0.15 * math.sin(k * 2.1))')
d = sub(d, 'max(ci.get("speed", 0.0), 0.6)', 'max(ci.get("speed", 0.0) * actor.height / 1.75, 0.5)')
d = sub(d, r'''                    pr = world.props[ev["prop"]]
                    if ev.get("to_prop"):''', r'''                    pr = world.props[ev["prop"]]
                    for o in descendants(pr.root):
                        o.hide_render = o.hide_viewport = False
                    if ev.get("to_prop"):''')
d = sub(d, r'''for v in ev.get("rotation", [0, 0, 0]))
                        pr.root.scale = Vector((1, 1, 1))''', r'''for v in ev.get("rotation", [0, 0, 0]))
                        pr.root.scale = Vector((1, 1, 1)) * float(ev.get("scale", 1.0))''')
d = sub(d, 'wp = pr.root.matrix_world.translation.copy()', r'''wp = pr.root.matrix_world.translation.copy()
                            ev["_s0"] = pr.root.matrix_world.to_scale()[0]''')
d = sub(d, '                        p0, dt = ev["_p0"], t - te', r'''                        pr.root.parent = None
                        pr.root.scale = Vector((1, 1, 1)) * (ev["_s0"] + (1 - ev["_s0"]) * min(1.0, (t - te) / dd))
                        p0, dt = ev["_p0"], t - te''')
d = sub(d, '    sc.view_settings.view_transform = "Standard"', r'''    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = 0.9 if look.get("hall") else 0.0''')
d = sub(d, 'sh.background_type = "WORLD"', 'sh.background_type, sh.show_cavity = "WORLD", True')
open('director.py', 'w').write(d)

p = open('props.py').read()
p = cut(p, '    dirt = mat("dirt"', '    pine_m, trunk_m =', r'''    cell = S / N

    def gz(x, y):
        fx, fy = (x + S / 2) / cell, (y + S / 2) / cell
        i, j = max(0, min(N - 1, int(fx))), max(0, min(N - 1, int(fy)))
        u, v = fx - i, fy - j
        a = j * (N + 1) + i
        return (verts[a][2] * (1 - u) + verts[a + 1][2] * u) * (1 - v) + (verts[a + N + 1][2] * (1 - u) + verts[a + N + 2][2] * u) * v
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
''')
p = sub(p, 'for tx, ty in trail_pts) < 5', 'for tx, ty in path) < 4.5')
p = sub(p, '(lambda x, y: mountain_height(x, y, p))', 'gz')
p = cut(p, '    for k in range(petals):', '    def update(t, state):', r'''    for k in range(petals):
        a = k * 2 * math.pi / petals
        add(coll, "ico", pm, "petal", loc=(math.cos(a) * 0.075, math.sin(a) * 0.075, 0), rot=(0, -0.35, a), scale=(0.085, 0.045, 0.016), r=1.0, sub=1, parent=head)
    add(coll, "ico", mat("pistil", "#ffd84a", rough=0.6), "pistil", loc=(0, 0, 0.015), r=0.032, sub=1, parent=head)

''')
p = sub(p, 'def gen_door(', r'''def gen_cap(ctx, color="#c0392b", **p):
    coll = ctx.collection("props")
    root = empty(coll, "cap")
    add(coll, "cone", mat("cap_" + color, color, rough=0.9), "capcone", loc=(0, 0, 0.12), r=0.11, h=0.3, seg=16, parent=root)
    return Prop("cap", root, height=0.3)


def gen_door(''')
p = sub(p, '"sheep": gen_sheep}', '"sheep": gen_sheep, "cap": gen_cap}')
p = sub(p, '"lintel", "ceiling"}', '"lintel", "ceiling", "column", "capital"}')
p = sub(p, '"exit_door": (0, -L / 2 + 0.4)}', '"exit_door": (0, -L / 2 + 0.4), "gold_center": (0, 5.0)}')
open('props.py', 'w').write(p)
