import py_compile


def sub(s, old, new):
    assert s.count(old) == 1, (old[:60], s.count(old))
    return s.replace(old, new)


c = open('characters.py').read()
c = sub(c, 'R = 0.145 * k', 'R = 0.17 * k')
for old, new in (('0.062 * k * fat, 0.043 * k * fat', '0.08 * k * fat, 0.057 * k * fat'), ('tube(el, wr, 0.043 * k * fat, 0.033 * k)', 'tube(el, wr, 0.057 * k * fat, 0.044 * k)'),
                 ('tube(wr, tip, 0.038 * k, 0.032 * k, 2)', 'tube(wr, tip, 0.049 * k, 0.041 * k, 2)'), ('tube(hp, kn, 0.09 * k * fat, 0.062 * k * fat)', 'tube(hp, kn, 0.11 * k * fat, 0.08 * k * fat)'),
                 ('tube(kn, an, 0.062 * k * fat, 0.042 * k)', 'tube(kn, an, 0.08 * k * fat, 0.056 * k)'), ('tube(heel, end, 0.053 * k, 0.043 * k, 3)', 'tube(heel, end, 0.066 * k, 0.054 * k, 3)')):
    c = sub(c, old, new)
c = sub(c, 'actor.nodes = kids(actor.root)', r'''actor.nodes = kids(actor.root)
    actor.height = head_b.z + 2 * R  # frame shots around the visible head''')
open('characters.py', 'w').write(c)

d = open('director.py').read()
d = sub(d, 'len(pts) + Vector((0, 0, 0.55 * size))', 'len(pts) + Vector((0, 0, 0.45 * size))')
d = sub(d, 'min(q.z for q in pts) + 1.8 * size)', 'min(q.z for q in pts) + 2.6 * size)')
d = sub(d, r'''            lin = P.srgb(place.get("sky", "#bcd8f2"))''', r'''            sc.display.light_direction = (0.35, -0.5, 0.8)
            lin = P.srgb(place.get("sky", "#bcd8f2"))''')
open('director.py', 'w').write(d)

f = open('film.py').read()
f = sub(f, 'target, cam["framing"] = fallers[:4] if len(fallers) > 1 else fallers[0], "wide"', 'target, cam["framing"] = present[:4] if len(present) > 1 else present[0], "wide"')
f = sub(f, 'A.save("out/%s.wav" % sid, track)', r'''A.save("out/%s.wav" % sid, track)
        log("audio %s: narration %.1fs peak %.2f, character line: %s" % (sid, len(narr) / A.SR, abs(narr).max(), said is not None))''')
f = sub(f, 'Arr(PART, 1, 8)), 0, 6)', 'Arr(PART, 1, 5)), 0, 5)')
f = sub(f, 'cast_schema(len(texts)), 2600)', 'cast_schema(len(texts)), 5000)')
open('film.py', 'w').write(f)
for name in ('director.py', 'characters.py', 'film.py'):
    py_compile.compile(name, doraise=True)
