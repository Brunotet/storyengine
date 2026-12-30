import copy
import json
import urllib.request


def sub(s, old, new):
    assert s.count(old) == 1, (old[:60], s.count(old))
    return s.replace(old, new)


d = open('director.py').read()
d = sub(d, '(0.001 if u < 0 else (1 + 0.12 * math.sin(min(u, 1) * math.pi)) * smooth(u))', 'max(0.001, (1 + 0.12 * math.sin(max(0.0, min(u, 1)) * math.pi)) * smooth(max(u, 0.0)))')
open('director.py', 'w').write(d)

b = open('brain.py').read()
b = sub(b, r'''import ast
''', r'''import ast
import copy
import math
''')
b = sub(b, 'if who not in pos:', 'if who not in pos and who not in carried:')
new = r'''def places_xy(gen):
    f = next(n for n in ast.parse(open("props.py").read()).body if isinstance(n, ast.FunctionDef) and n.name == gen)
    env = {"math": math}
    if f.args.kwarg:
        env[f.args.kwarg.arg] = {}
    names = [a.arg for a in f.args.args]
    for name, dflt in zip(names[len(names) - len(f.args.defaults):], f.args.defaults):
        env[name] = ast.literal_eval(dflt)
    for n in ast.walk(f):
        if isinstance(n, ast.Assign):
            if any(getattr(t, "id", "") == "anchors" for t in n.targets):
                value = eval(compile(ast.Expression(n.value), "x", "eval"), env)
                return {k: (v[0], v[1]) for k, v in value.items()}
            try:
                exec(compile(ast.Module(body=[n], type_ignores=[]), "x", "exec"), env)
            except Exception:
                pass


XY = dict(places_xy("gen_mountain"))
XY.update(places_xy("gen_treasure_hall"))
SYSTEM += "\nPlace positions in metres (characters who interact must be within 3 m): " + ", ".join("%s(%d,%d)" % (k, v[0], v[1]) for k, v in XY.items())


def polish(movie, actions):
    """General film-craft rules the machine applies to any story."""
    assets = {a["id"]: a for a in movie["assets"]}
    chars = {i for i, a in assets.items() if a["kind"] == "character"}
    flocks = {i for i, a in assets.items() if a["kind"] == "flock"}
    hats = {i: a["accessories"][0]["prop"] for i, a in assets.items() if a.get("accessories")}
    held = {}
    cx, cy = XY["hall_center"]

    def xy(s):
        return XY[s["at"]][0] + s["offset"][0], XY[s["at"]][1] + s["offset"][1]

    def beside(at, x, y):
        ax, ay = XY[at]
        dist = math.hypot(cx - ax, cy - ay) or 1.0
        return x + (cx - ax) / dist * 1.5, y + (cy - ay) / dist * 1.5

    for n, sh in enumerate(movie["shots"]):
        action = actions[n].lower() if n < len(actions) else ""
        hall = sh["setting"] == "treasure_hall"
        ev, st, cam = sh["events"], sh["staging"], sh["camera"]
        # flocks stay outdoors and never block a tight shot
        if hall or cam["framing"] in ("extreme_close", "close", "medium"):
            st[:] = [s for s in st if s.get("actor") not in flocks]
            ev[:] = [e for e in ev if e.get("actor") not in flocks]
        actors = {s["actor"]: s for s in st if s.get("actor") in chars}
        # what is held stays held
        ev[:] = [e for e in ev if not (e["do"] == "attach" and e["t"] <= 0.2 and e["prop"] in held)]
        for prop, (who, att) in held.items():
            if who in actors:
                st[:] = [s for s in st if s.get("prop") != prop]
                ev.insert(0, dict(att, t=0.0))
        # leaving through a door: start inside, run out, then it slams
        door = next((s for s in st if s.get("prop") and assets[s["prop"]]["gen"] == "door"), None)
        if door and actors and any(e.get("anim") == "door_slam" for e in ev):
            who = next((w for w, _ in held.values() if w in actors), next(iter(actors)))
            door["at"], door["offset"] = "exit_door", [-3.0, 0.3]
            actors[who].update(at="exit_door", offset=[0.4, 3.2], heading=-90, clip="run")
            st[:] = [s for s in st if s.get("actor", who) == who]
            actors = {who: actors[who]}
            ev[:] = [e for e in ev if e["do"] == "attach"] + [
                {"t": 0.0, "actor": who, "do": "move", "path": [[0.4, -2.0, "exit_door"]], "speed": 3.6},
                {"t": 1.3, "do": "prop_anim", "prop": door["prop"], "anim": "door_slam", "duration": 0.35},
                {"t": 1.65, "do": "camera_shake", "amount": 1.0, "duration": 0.55}]
            sh["duration"] = 2.8
            cam = sh["camera"] = {"framing": "wide", "target": "exit_door", "side": "front", "angle": "eye", "move": "static", "distance_scale": 1.4}
        # picking something up: walk to it, face it, bend, then hold it
        for att in [e for e in ev if e["do"] == "attach" and "actor" in e and e["t"] > 0.2]:
            who = att["actor"]
            spot = next((s for s in st if s.get("prop") == att["prop"]), None)
            if who in actors and spot:
                ox, oy = spot["offset"]
                actors[who].update(at=spot["at"], offset=[ox - 1.6, oy], heading=0)
                ev[:] = [e for e in ev if not (e.get("actor") == who and (e["do"] == "move" and e["t"] < att["t"] or e["do"] == "gesture" and e["name"] == "reach"))]
                reach = round(max(att["t"] - 0.7, 1.4), 2)
                ev.append({"t": 0.0, "actor": who, "do": "move", "path": [[ox - 0.55, oy, spot["at"]]], "speed": 1.1})
                ev.append({"t": reach, "actor": who, "do": "gesture", "name": "reach", "duration": 1.2})
                att["t"] = round(reach + 0.6, 2)
        # a pinning gesture while holding something means: wear it
        for e in [e for e in ev if e["do"] == "gesture" and e["name"] == "pin"]:
            who = e["actor"]
            taken = [a for a in ev if a["do"] == "attach" and a.get("actor") == who]
            holding = [p for p, (w, _) in held.items() if w == who] + [a["prop"] for a in taken]
            if holding and who in hats and not any(a["do"] == "attach" and a.get("to_prop") for a in ev):
                e["t"] = round(max([e["t"]] + [a["t"] + 0.6 for a in taken]), 2)
                ev.append({"t": round(e["t"] + 0.6, 2), "do": "attach", "prop": holding[-1], "to_prop": hats[who], "offset": [0.1, 0.0, -0.07], "rotation": [0, 20, 0], "scale": 0.55})
        # if the shot says something falls, it has to fall
        if ("fall" in action or "drop" in action) and not any(e.get("anim") == "fall" for e in ev):
            loose = [p for p, (w, _) in held.items() if w in actors]
            if loose:
                ev.append({"t": round(sh["duration"] * 0.4, 2), "do": "prop_anim", "prop": loose[-1], "anim": "fall", "duration": 1.0})
        # stand beside a gold heap, not inside it
        for s in actors.values():
            if s["at"].startswith("gold_"):
                s["offset"] = list(beside(s["at"], *s["offset"]))
        for e in ev:
            if e["do"] == "move" and e["path"][-1][2].startswith("gold_"):
                p = e["path"][-1]
                p[0], p[1] = beside(p[2], p[0], p[1])
        # people who share a shot stand together and never on the same spot
        if len(actors) > 1:
            lead = cam["target"] if cam["target"] in list(actors) else next(iter(actors))
            k = 0
            for who, s in actors.items():
                if who != lead and math.dist(xy(s), xy(actors[lead])) > 4:
                    k += 1
                    s["at"], s["offset"] = actors[lead]["at"], [actors[lead]["offset"][0] + 1.4 * k, actors[lead]["offset"][1]]
            used = []
            for e in ev:
                if e["do"] == "move":
                    p = e["path"][-1]
                    while any(a != e["actor"] and p[2] == q[2] and abs(p[0] - q[0]) < 0.9 and abs(p[1] - q[1]) < 0.9 for a, q in used):
                        p[0] += 1.4
                    used.append((e["actor"], p))
        if cam["framing"] not in ("close", "extreme_close") and cam["target"] in list(actors) and len(actors) > 1:
            cam["target"] = [cam["target"], next(w for w in actors if w != cam["target"])]
        # show the ground when someone bends or something drops
        if any(e.get("name") in ("reach", "gather") or e.get("anim") == "fall" for e in ev) and cam["framing"] in ("medium", "close", "extreme_close"):
            cam["framing"] = "medium_wide"
        # indoors, film a place from the room side
        if hall and isinstance(cam["target"], str) and cam["target"] in XY:
            tx, ty = XY[cam["target"]]
            cam["world_heading"] = round(math.degrees(math.atan2(cy - ty, cx - tx))) if (tx, ty) != (cx, cy) else -90
            cam["side"] = "front"
        ev.sort(key=lambda e: e["t"])
        sh["duration"] = max(sh["duration"], round(ev[-1]["t"] + 0.8, 2) if ev else 2)
        for e in ev:
            if e["do"] == "attach":
                who = e.get("actor") or held.get(e["prop"], (next(iter(actors), None),))[0]
                held[e["prop"]] = (who, dict(e, t=0.0))
            elif e.get("anim") == "fall":
                held.pop(e["prop"], None)


def main():
    replay = sys.argv[1] == "--replay"
    before = []
    if replay:
        lines = open("prev_log.txt").read().splitlines()
        cast = json.loads([l for l in lines if l.startswith("CAST ")][-1][5:])
        saved = [l for l in lines if l.startswith("RAW ")]
        movie = json.loads(saved[-1][4:]) if saved else json.load(open("prev_story.json"))
    else:
        story = open(sys.argv[1]).read().strip()
        cast = fix_cast(ask("STORY: " + story + "\n\nList the characters, any flock of sheep, the objects the story needs and the shot list. For an object use builtin door or flower when it fits (parts = []). Otherwise builtin = none and model it from parts: pos is the centre of the part with the object standing on z=0, size is width, depth, height, rot is in degrees.", CAST, 2500))
    log("CAST", json.dumps(cast))
    if not replay:
        outline = "\n".join("%d. [%s] %s" % (i + 1, s["setting"], s["action"]) for i, s in enumerate(cast["shots"]))
        names = json.dumps({k: [x["id"] for x in cast[k]] for k in ("characters", "flocks", "objects")})

        def write_shot(i, carried, note=""):
            s = cast["shots"][i]
            have = ", ".join("%s is on %s" % (p, w) for p, (w, _) in carried.items()) or "nothing"
            user = "STORY: %s\n\nCAST: %s\nSHOT LIST:\n%s\n\nCarried right now: %s.\nWrite shot %d in %s: %s%s" % (story, names, outline, have, i + 1, s["setting"], s["action"], note)
            return convert(cast, i + 1, s["setting"], ask(user, shot_schema(cast, s["setting"]), 900), carried)

        carried, shots = {}, []
        for i in range(len(cast["shots"])):
            before.append(dict(carried))
            shots.append(write_shot(i, carried))
            log("SHOT", json.dumps(shots[-1]))
        movie = {"title": "generated", "seed": 11, "assets": assets(cast), "shots": shots}
    log("RAW", json.dumps(movie))
    actions = [s["action"] for s in cast["shots"]]

    def build():
        m = copy.deepcopy(movie)
        polish(m, actions)
        json.dump(m, open("story_gen.json", "w"), indent=1)
        return m

    def render(i):
        sid = build()["shots"][i]["id"]
        shutil.rmtree(os.path.join("out", sid), ignore_errors=True)
        r = subprocess.run([sys.executable, "director.py", "--", "--story", "story_gen.json", "--lib", "library", "--models", "models",
                            "--out", "out", "--fps", "12", "--size", "640x360", "--shots", sid], capture_output=True, text=True)
        if r.returncode or not os.path.isdir(os.path.join("out", sid)):
            return ["the renderer crashed: " + (r.stderr or r.stdout)[-600:]]
        rep = json.load(open("out/report.json"))
        return ["%s is outside the picture for %d%% of the shot" % (who, 100 * off / total)
                for who, (off, total) in rep.get("checks", {}).get(sid, {}).items() if total and off / total > 0.4]

    result = {}
    for i in range(len(movie["shots"])):
        problems = render(i)
        log("RENDERED", movie["shots"][i]["id"], problems or "clean")
        if problems and not replay:
            old = movie["shots"][i]
            movie["shots"][i] = write_shot(i, dict(before[i]), "\nYour last version failed: " + "; ".join(problems) + ". Change the camera or the positions to fix it.")
            again = render(i)
            log("FIXED", movie["shots"][i]["id"], again or "clean")
            if len(again) > len(problems):
                movie["shots"][i] = old
                render(i)
            else:
                problems = again
        result[movie["shots"][i]["id"]] = problems
    build()
    json.dump({"problems": result}, open("out/report.json", "w"), indent=1)
    log("DONE", json.dumps(result))


'''
i, j = b.index('def main():'), b.index('if __name__')
b = b[:i] + new + b[j:]
open('brain.py', 'w').write(b)

# try the new rules on the last real model output before committing
import brain
base = 'https://raw.githubusercontent.com/Brunotet/storyengine/previews/'
movie = json.load(urllib.request.urlopen(base + 'story_gen.json'))
lines = urllib.request.urlopen(base + 'brain_log.txt').read().decode().splitlines()
cast = json.loads([l for l in lines if l.startswith('CAST ')][-1][5:])
m = copy.deepcopy(movie)
brain.polish(m, [s['action'] for s in cast['shots']])
evs = [e for s in m['shots'] for e in s['events']]
assert any(e.get('to_prop') for e in evs), 'nothing gets worn'
assert any(e.get('anim') == 'fall' for e in evs), 'nothing falls'
print('rules ok')
