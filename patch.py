import py_compile


def sub(s, old, new):
    assert s.count(old) == 1, (old[:60], s.count(old))
    return s.replace(old, new)


p = open('props.py').read()
p = sub(p, 'def gen_door(', r'''def gen_parts(ctx, parts=(), **p):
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


def gen_door(''')
p = sub(p, '"cap": gen_cap}', '"cap": gen_cap, "parts": gen_parts}')
open('props.py', 'w').write(p)

d = open('director.py').read()
d = sub(d, '            bpy.ops.render.render(write_still=True)', r'''            if f % 4 == 0:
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
            bpy.ops.render.render(write_still=True)''')
open('director.py', 'w').write(d)

# dry run of the brain before spending a long job on it
py_compile.compile('sheets.py', doraise=True)
import brain

hexes = {k: '#aaaaaa' for k in ('skin', 'top', 'bottom', 'shoes', 'headwear_color')}
c = brain.fix_cast({'characters': [dict(hexes, id='man', height_m=1.7, headwear='hat')], 'flocks': [{'id': 'flock', 'count': 3}],
                    'objects': [{'id': 'ball', 'builtin': 'none', 'color': '#aaaaaa', 'parts': []}], 'shots': []})
brain.assets(c)
brain.shot_schema(c, 'mountain')
ev = {'speed': 1, 'duration': 1, 'x': 0, 'y': 0}
raw = {'duration': 3, 'look': 'overcast', 'camera': {'framing': 'wide', 'target': 'man', 'side': 'front', 'angle': 'eye', 'move': 'static'},
       'staging': [{'id': i, 'at': 'trail_mid', 'x': 0, 'y': 0, 'face': 'trail_high'} for i in ('man', 'ball', 'flock')],
       'events': [dict(ev, t=0, do='attach', who='ball', to='man', name='head'), dict(ev, t=1, do='move', who='man', to='trail_high', name='none')]}
assert len(brain.convert(c, 1, 'mountain', raw, {})['events']) == 3
print('brain dry run ok')
