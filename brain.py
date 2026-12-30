"""The brain: a story goes in, the model writes the scenes, the engine renders, checks go back to the model."""
import ast
import copy
import math
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

URL = "http://127.0.0.1:8080/v1/chat/completions"
LOG = open("brain_log.txt", "a")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.write(s + "\n")
    LOG.flush()


def dict_keys(path, name, func=None):
    """The machine reads what it can do from its own source."""
    tree = ast.parse(open(path).read())
    if func:
        tree = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == func][0]
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) and any(getattr(t, "id", "") == name for t in n.targets):
            return [k.value for k in n.value.keys]
    raise SystemExit("brain cannot read " + name + " from " + path)


SETTINGS = {s: dict_keys("props.py", "anchors", "gen_" + s) for s in ("mountain", "treasure_hall")}
LOOKS = dict_keys("director.py", "LOOKS")
FRAMING = dict_keys("director.py", "FRAMING")
SIDES = dict_keys("director.py", "SIDES")
ANGLES = dict_keys("director.py", "ANGLES")
GESTURES = dict_keys("director.py", "GESTURES")
MOVES = ["static", "push_in_slow", "orbit_left", "orbit_right", "crane_up", "crane_down", "handheld"]
CLIPS = ["idle", "walk", "run", "agree", "headshake", "sad_pose", "sneak_pose", "samba"]
SLOTS = ["right_hand", "left_hand", "head"]
DOS = ["move", "face", "clip", "gesture", "attach", "door_slam", "fall", "appear", "follow", "camera_shake"]


def O(**p):
    return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}


def A(items, lo, hi):
    return {"type": "array", "items": items, "minItems": lo, "maxItems": hi}


def E(values):
    return {"type": "string", "enum": list(values)}


N = {"type": "number"}
ID = {"type": "string", "pattern": "^[a-z][a-z_]{1,18}$"}
COL = {"type": "string", "pattern": "^#[0-9a-f]{6}$"}
V3 = A(N, 3, 3)
PART = O(shape=E(["box", "sphere", "cylinder", "cone"]), color=COL, pos=V3, size=V3, rot=V3)
CAST = O(
    characters=A(O(id=ID, height_m=N, skin=COL, top=COL, bottom=COL, shoes=COL, headwear=E(["none", "hat", "cap"]), headwear_color=COL), 1, 4),
    flocks=A(O(id=ID, count={"type": "integer"}), 0, 1),
    objects=A(O(id=ID, builtin=E(["none", "door", "flower"]), color=COL, parts=A(PART, 0, 10)), 0, 5),
    shots=A(O(setting=E(SETTINGS), action={"type": "string", "maxLength": 140}), 3, 10))

SYSTEM = """You direct a 3D animation machine. You turn a story into data the machine renders. Answer with JSON only.
Units are metres, z is up. x and y are small offsets (-4 to 4) from a named place.
Places: """ + "; ".join(k + ": " + ", ".join(v) for k, v in SETTINGS.items()) + """.
mountain = outdoor hills, a trail and pine trees. treasure_hall = indoor hall with gold heaps, gems, chests and an exit door (place exit_door).
Directing rules:
- One clear action per shot, 2 to 6 seconds. Show every story beat in order.
- camera target = who or what the viewer must look at. framing close for small things, medium for talking, medium_wide or wide for walking.
- Stage everything that must be visible. Keep characters 1 to 2 m apart.
- move: who walks to a place or to another thing. speed 1.2 is a walk, 3 is a run.
- gesture names: wave and wave_left (come here), offer (present), reach (bend and pick up), pin (hand to head), gather (grab with both hands).
- To pick up an object: move next to it, gesture reach, then attach (who=object, to=character, name=right_hand). To wear it on the hat: attach with name=head.
- door_slam and fall act on an object (who=object). appear makes a character pop into view. follow makes a flock follow someone.
- x, y, speed, duration and name are ignored when an event does not need them."""


def ask(user, schema, limit):
    for attempt in range(3):
        body = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                "temperature": 0.4 + 0.2 * attempt, "max_tokens": limit * (attempt + 1), "cache_prompt": True,
                "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {"type": "json_schema", "json_schema": {"name": "out", "schema": schema}}}
        t = time.time()
        try:
            req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
            r = json.load(urllib.request.urlopen(req, timeout=5400))
            u = r.get("usage", {})
            log("llm %.0fs prompt=%s out=%s" % (time.time() - t, u.get("prompt_tokens"), u.get("completion_tokens")))
            return json.loads(r["choices"][0]["message"]["content"])
        except Exception as e:
            detail = e.read().decode()[:400] if hasattr(e, "read") else str(e)[:400]
            log("llm attempt", attempt + 1, "failed after %.0fs:" % (time.time() - t), detail)
    raise SystemExit("the model gave no usable answer")


def clamp(v, lo, hi):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return lo


def fix_cast(c):
    seen = {a for v in SETTINGS.values() for a in v} | {"none", "hat", "cap"}
    for group in ("characters", "flocks", "objects"):
        for item in c[group]:
            base, k = item["id"], 0
            while item["id"] in seen:
                item["id"] = base + "_" + "bcdefghij"[k]
                k += 1
            seen.add(item["id"])
    worn = set()
    for ch in c["characters"]:
        if ch["headwear"] in worn:
            ch["headwear"] = "none"
        worn.add(ch["headwear"])
    return c


def assets(c):
    out = []
    for ch in c["characters"]:
        a = {"id": ch["id"], "kind": "character", "model": "xbot", "height_m": clamp(ch["height_m"], 0.6, 2.2),
             "outfit": {k: ch[k] for k in ("skin", "top", "bottom", "shoes")}}
        if ch["headwear"] != "none":
            a["accessories"] = [{"prop": ch["headwear"], "slot": "head", "params": {"color": ch["headwear_color"]}}]
        out.append(a)
    for f in c["flocks"]:
        out.append({"id": f["id"], "kind": "flock", "animal": "sheep", "count": int(clamp(f["count"], 1, 10))})
    for o in c["objects"]:
        a = {"id": o["id"], "kind": "prop", "gen": o["builtin"], "params": {}}
        if o["builtin"] == "door":
            a["params"] = {"width": 6.0, "height": 5.6}
        elif o["builtin"] == "flower":
            a["params"] = {"color": o["color"], "height": 0.5}
        else:
            a["gen"] = "parts"
            parts = [dict(p, pos=[clamp(v, -6, 6) for v in p["pos"]], size=[clamp(v, 0.02, 8) for v in p["size"]]) for p in o["parts"]]
            a["params"] = {"parts": parts or [{"shape": "box", "color": o["color"], "pos": [0, 0, 0.25], "size": [0.5, 0.5, 0.5], "rot": [0, 0, 0]}]}
        out.append(a)
    return out


def shot_schema(c, setting):
    chars = [x["id"] for x in c["characters"]]
    things = [x["id"] for x in c["objects"]]
    ids = chars + things + [x["id"] for x in c["flocks"]]
    places = SETTINGS[setting]
    return O(duration=N, look=E(LOOKS),
             camera=O(framing=E(FRAMING), target=E(chars + things + places), side=E(SIDES), angle=E(ANGLES), move=E(MOVES)),
             staging=A(O(id=E(ids), at=E(places), x=N, y=N, face=E(chars + places)), 1, 6),
             events=A(O(t=N, do=E(DOS), who=E(ids), to=E(ids + places + ["none"]), name=E(CLIPS + GESTURES + SLOTS + ["none"]), speed=N, duration=N, x=N, y=N), 0, 7))


def convert(c, n, setting, raw, carried):
    """Model output -> engine format. Impossible things are dropped and logged."""
    chars = {x["id"]: x for x in c["characters"]}
    things = {x["id"]: x for x in c["objects"]}
    flocks = {x["id"] for x in c["flocks"]}
    places = SETTINGS[setting]
    pos = {}
    for s in raw["staging"]:
        s["x"], s["y"] = clamp(s["x"], -4, 4), clamp(s["y"], -4, 4)
        pos.setdefault(s["id"], s)
    staging, spots = [], []
    for i, s in pos.items():
        if i in chars:
            while any(s["at"] == a and abs(s["x"] - x) < 0.8 and abs(s["y"] - y) < 0.8 for a, x, y in spots):
                s["x"] += 1.2
            spots.append((s["at"], s["x"], s["y"]))
            face = s["face"]
            if face == i or (face in chars and face not in pos):
                face = s["at"]
            staging.append({"actor": i, "at": s["at"], "offset": [s["x"], s["y"]], "heading": "toward:" + face, "clip": "idle"})
        elif i in things:
            off = [s["x"], s["y"]]
            if things[i]["builtin"] == "door" and s["at"] == "exit_door":
                off = [-3.0, 0.3]
            staging.append({"prop": i, "at": s["at"], "offset": off, "heading": 0})
        else:
            staging.append({"actor": i, "at": s["at"]})
    dur = clamp(raw["duration"], 2, 7)
    heads = {i: ch["headwear"] for i, ch in chars.items() if ch["headwear"] != "none"}
    events = [dict(ev, t=0.0) for wearer, ev in carried.values() if wearer in pos]
    for e in sorted(raw["events"], key=lambda e: e["t"]):
        do, who, to, name = e["do"], e["who"], e["to"], e["name"]
        t = round(clamp(e["t"], 0, dur - 0.3), 2)
        d = clamp(e["duration"], 0.4, 3.0)
        if do == "camera_shake":
            events.append({"t": t, "do": do, "amount": 1.0, "duration": min(d, 1.0)})
            continue
        if who not in pos and who not in carried:
            log("  dropped", do, "for", who, "(not in this shot)")
            continue
        if do == "move" and who in chars and to != who and (to in places or to in pos):
            dest = [clamp(e["x"], -4, 4), clamp(e["y"], -4, 4), to] if to in places else [pos[to]["x"] - 0.7, pos[to]["y"], pos[to]["at"]]
            events.append({"t": t, "actor": who, "do": do, "path": [dest], "speed": clamp(e["speed"], 0.8, 3.5)})
        elif do == "face" and who in chars and to != who and (to in places or to in pos):
            events.append({"t": t, "actor": who, "do": do, "target": to if to in places or to in chars else pos[to]["at"]})
        elif do == "clip" and who in chars and name in CLIPS:
            events.append({"t": t, "actor": who, "do": do, "clip": name, "loop": name in ("idle", "walk", "run", "samba")})
        elif do == "gesture" and who in chars and name in GESTURES:
            events.append({"t": t, "actor": who, "do": do, "name": name, "duration": d})
        elif do == "appear" and who in chars:
            events.append({"t": t, "actor": who, "do": do, "duration": 0.5})
        elif do == "attach" and who in things and to in chars and to in pos:
            if name == "head" and to in heads:
                ev = {"t": t, "do": do, "prop": who, "to_prop": heads[to], "offset": [0.1, 0.0, -0.07], "rotation": [0, 20, 0], "scale": 0.55}
            else:
                ev = {"t": t, "actor": to, "do": do, "prop": who, "slot": name if name in SLOTS else "right_hand"}
            events.append(ev)
            carried[who] = (to, ev)
        elif do in ("door_slam", "fall") and who in things:
            events.append({"t": t, "do": "prop_anim", "prop": who, "anim": do, "duration": 0.35 if do == "door_slam" else 1.0})
            if do == "fall":
                carried.pop(who, None)
        elif do == "follow" and who in flocks and to in chars and to in pos:
            events.append({"t": 0.0, "actor": who, "do": do, "target": to, "lag": 1.7})
        else:
            log("  dropped impossible event:", do, who, to, name)
    movers = [e["actor"] for e in events if e["do"] == "move"]
    for f in flocks:
        if f in pos and movers and not any(e["do"] == "follow" for e in events):
            events.append({"t": 0.0, "actor": f, "do": "follow", "target": movers[0], "lag": 1.7})
    target = raw["camera"]["target"]
    if (target in chars or target in things) and target not in pos:
        target = next((i for i in pos if i in chars), places[0])
    cam = dict(raw["camera"], target=target)
    look = raw["look"]
    if setting == "treasure_hall":
        look = "golden_hall"
        if target in places:
            cam["world_heading"] = -90
    elif look == "golden_hall":
        look = "storybook_dusk"
    return {"id": "s%02d" % n, "setting": setting, "look": look, "duration": dur, "camera": cam, "staging": staging, "events": events}


def places_xy(gen):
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


if __name__ == "__main__":
    main()
