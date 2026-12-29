import json


def sub(s, old, new):
    assert s.count(old) == 1, (old[:70], s.count(old))
    return s.replace(old, new)


st = json.load(open('story_shepherd.json'))
st['assets'][0]['outfit'] = {'skin': '#eab58a', 'top': '#c4823f', 'bottom': '#93805a', 'shoes': '#5a3d28'}
for sh in st['shots']:
    for e in sh['events']:
        if e.get('to_prop') == 'hat':
            e['offset'], e['scale'] = [0.11, 0.0, -0.08], 0.65
    if sh['id'] == 's04':
        [e for e in sh['events'] if e.get('name') == 'wave'][0]['name'] = 'wave_left'
json.dump(st, open('story_shepherd.json', 'w'), indent=1)

d = open('director.py').read()
d = sub(d, 'max(vis, 1.45) * size', 'max(vis, 1.75) * size')
d = sub(d, '"wave": lambda s: {"RightArm": (0.2, 0.9, 0.35), "RightForeArm": (0.55 * s, 0.1, 1.0)},', r'''"wave": lambda s: {"RightArm": (0.45, 0.6, 0.65), "RightForeArm": (0.2 + 0.55 * s, 0.1, 1.0)},
    "wave_left": lambda s: {"LeftArm": (0.45, -0.6, 0.65), "LeftForeArm": (0.2 + 0.55 * s, -0.1, 1.0)},''')
d = sub(d, '"reach": lambda s: {"Spine": (0.8, 0.0, 0.6), "RightArm": (0.6, 0.15, -0.8), "RightForeArm": (0.7, 0.0, -0.7)},', '"reach": lambda s: {"Spine": (1.0, 0.0, -0.1), "RightArm": (0.15, 0.1, -1.0), "RightForeArm": (0.12, 0.0, -1.0)},')
d = sub(d, 'if look.get("hall") else 0.0', 'if look.get("hall") else 0.35')
open('director.py', 'w').write(d)

p = open('props.py').read()
assert p.count('    cell = S / N') == 1 and p.count('    dirt = mat("dirt"') == 1 and '_obj("terrain", me,' in p
i, j = p.index('    cell = S / N'), p.index('    dirt = mat("dirt"')
p = p[:i] + r'''    import bmesh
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
''' + p[j:]
open('props.py', 'w').write(p)
