import py_compile


def sub(s, old, new):
    assert s.count(old) == 1, (old[:60], s.count(old))
    return s.replace(old, new)


d = open('director.py').read()
d = sub(d, 'import props as P  # noqa: E402', r'''import characters as C  # noqa: E402
import props as P  # noqa: E402
import sets as S  # noqa: E402''')
d = sub(d, r'''            self.outfit(spec["outfit"])
        self.visible = True''', r'''            self.outfit(spec["outfit"])
        if spec.get("look"):
            C.dress(self, spec["look"])
        self.visible = True''')
d = sub(d, r'''            spec = SETTINGS[name]
            prop, ground = P.GENERATORS[spec["gen"]](self.ctx, origin=spec["origin"])''', r'''            places = story.get("places", {})
            if name in places:
                prop, ground = S.build(self.ctx, name, places[name], (600.0 + 120.0 * sorted(places).index(name), 0.0, 0.0))
            else:
                spec = SETTINGS[name]
                prop, ground = P.GENERATORS[spec["gen"]](self.ctx, origin=spec["origin"])''')
d = sub(d, 'if c.name == "env_" + ("mountain" if name == "mountain" else "hall"):', 'if c.name == "env_" + {"mountain": "mountain", "treasure_hall": "hall"}.get(name, name):')
d = sub(d, r'''        setup_render(shot.get("look", "storybook_dusk"))''', r'''        setup_render(shot.get("look", "storybook_dusk"))
        place = story.get("places", {}).get(setting)
        if place:
            lin = P.srgb(place.get("sky", "#bcd8f2"))
            sc.world.color = lin
            bg = sc.world.node_tree.nodes.get("Background")
            if bg:
                bg.inputs["Color"].default_value = (*lin, 1.0)''')
d = sub(d, r'''                    actor.root.location = p + Vector((0, 0, root[2]))
            for fid, (leader, p0) in flocks.items():''', r'''                    actor.root.location = p + Vector((0, 0, root[2]))
                C.perform(actor, t, events, p, th, world.ground)
            if place:
                world.settings[setting].frame(t, events)
            for fid, (leader, p0) in flocks.items():''')
d = sub(d, '        V = max(max(vis, 1.75) * size, (Vector((line.x, line.y, 0)).length * 1.3 + 1.2) * H_PX / W_PX)', r'''        V = max(max(vis, 1.75) * size, (Vector((line.x, line.y, 0)).length * 1.3 + 1.2) * H_PX / W_PX)
        V = max(V, max(q.z for q in pts) - min(q.z for q in pts) + 1.8 * size)''')
d = sub(d, '    loc = tp + Vector((math.cos(base) * math.cos(el)', r'''    if "azimuth" in spec:
        base = math.radians(spec["azimuth"])
    loc = tp + Vector((math.cos(base) * math.cos(el)''')
d = sub(d, '    "pin": lambda s:', r'''    "point": lambda s: {"RightArm": (1.0, 0.15, 0.1), "RightForeArm": (1.0, 0.0, 0.15)},
    "give": lambda s: {"RightArm": (0.8, 0.2, -0.35), "RightForeArm": (1.0, 0.0, 0.05)},
    "kick": lambda s: {"RightUpLeg": (0.9, 0.0, -0.45), "RightLeg": (1.0, 0.0, -0.15), "LeftArm": (0.2, -0.7, -0.4), "RightArm": (-0.3, 0.7, -0.4)},
    "smear": lambda s: {"Spine": (0.75, 0.0, 0.65), "RightArm": (0.65, 0.3 * s, -0.75), "RightForeArm": (0.75, 0.5 * s, -0.6)},
    "carry": lambda s: {"LeftArm": (0.55, -0.3, -0.75), "LeftForeArm": (1.0, 0.1, 0.1), "RightArm": (0.55, 0.3, -0.75), "RightForeArm": (1.0, -0.1, 0.1)},
    "flail": lambda s: {"LeftArm": (0.2, -0.6, 0.75), "RightArm": (0.2, 0.6, 0.75), "LeftForeArm": (0.3, -0.5 * s, 1.0), "RightForeArm": (0.3, 0.5 * s, 1.0),
                        "LeftUpLeg": (0.7, -0.1, -0.7), "RightUpLeg": (0.4, 0.1, -0.9)},
    "pin": lambda s:''')
open('director.py', 'w').write(d)
for f in ('director.py', 'characters.py', 'sets.py', 'audio.py'):
    py_compile.compile(f, doraise=True)
