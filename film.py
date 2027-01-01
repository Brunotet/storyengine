"""A script goes in, a narrated film comes out. The model casts and directs; the machine builds, voices, renders and checks."""
import ast
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

import audio as A

URL = "http://127.0.0.1:8080/v1/chat/completions"
LOG = open("film_log.txt", "a")
FPS = 12


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.write(s + "\n")
    LOG.flush()


def lit(path, name):
    for n in ast.parse(open(path).read()).body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == name for t in n.targets):
            return n.value
    raise SystemExit("cannot read " + name + " from " + path)


def keys(path, name):
    return [k.value for k in lit(path, name).keys]


SPOTS = ast.literal_eval(lit("sets.py", "SPOTS"))
MOODS = keys("characters.py", "EMOTIONS")
FRAMING = keys("director.py", "FRAMING")
ANGLES = keys("director.py", "ANGLES")
SIDES = {"front": 0, "three_quarter_left": -28, "three_quarter_right": 28, "left": -55, "right": 55}
MOVES = ["static", "push_in_slow", "crane_up", "crane_down", "handheld"]
DOS = ["walk", "run", "face", "wave", "point", "offer", "reach", "take", "give", "drop", "carry", "spread_soap", "kick_door", "open_door",
       "close_door", "slip", "nod", "shake_head", "sad", "sneak", "dance", "laugh", "mood"]
FEATURES = ["tree", "palm", "rock", "bush", "well", "stall", "tent", "water", "mountain", "fire"]


def O(**p):
    return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}


def Arr(items, lo, hi):
    return {"type": "array", "items": items, "minItems": lo, "maxItems": hi}


def E(values):
    return {"type": "string", "enum": list(values)}


N = {"type": "number"}
ID = {"type": "string", "pattern": "^[a-z][a-z_]{1,18}$"}
COL = {"type": "string", "pattern": "^#[0-9a-f]{6}$"}
V3 = Arr(N, 3, 3)
PART = O(shape=E(["box", "sphere", "cylinder", "cone"]), color=COL, pos=V3, size=V3, rot=V3)
PERSON = O(id=ID, gender=E(["male", "female"]), age=E(["child", "adult", "old"]), build=E(["slim", "average", "heavy"]), height_m=N, skin=COL,
           hair=E(["none", "short", "long", "bun"]), hair_color=COL, outfit=E(["tunic", "dress", "robe", "vest"]), top=COL, bottom=COL, shoes=COL,
           headwear=E(["none", "turban", "scarf", "hat", "cap"]), headwear_color=COL, beard=E(["none", "short", "long"]))


def cast_schema(n):
    return O(characters=Arr(PERSON, 1, 7), objects=Arr(O(id=ID, color=COL, parts=Arr(PART, 1, 5)), 0, 5),
             places=Arr(O(id=ID, type=E(SPOTS), ground=COL, sky=COL, features=Arr(E(FEATURES), 1, 3)), 1, 4), beat_places=Arr(ID, n, n))


def shot_schema(cast, kind):
    chars = [c["id"] for c in cast["characters"]]
    objs = [o["id"] for o in cast["objects"]]
    spots = list(SPOTS[kind])
    return O(camera=O(framing=E(FRAMING), target=E(chars + objs + spots), side=E(SIDES), angle=E(ANGLES), move=E(MOVES)),
             staging=Arr(O(id=E(chars + objs), at=E(spots), face=E(chars + objs + spots), mood=E(MOODS), holds=E(objs + ["none"])), 1, 6),
             events=Arr(O(t=N, who=E(chars), do=E(DOS), to=E(chars + objs + spots + MOODS + ["none"])), 0, 5),
             line=O(who=E(chars + ["none"]), text={"type": "string", "maxLength": 50}))


SYSTEM = """You direct a 3D animated film. Answer with JSON only.
Place types and their spots: """ + "; ".join(k + ": " + ", ".join(v) for k, v in SPOTS.items()) + """.
house = the street side of a house with a door, outside stairs and a flat roof. room = inside a home. open = a road in the country. market = a town square.
Rules:
- Each shot shows exactly what its sentence says. Everyone the sentence is about is on screen.
- mood is the feeling on each face. Use strong moods (angry, surprised, sly, laughing, scared, sad) when the story allows.
- holds is the object a person already carries when the shot starts, else none.
- events: t is when in the shot, 0 to 1. take: who grabs, to = the object or the person holding it. walk or run: to = a spot or a person. Use kick_door, spread_soap, slip, drop, give as the sentence needs.
- line: a few spoken words only if someone would clearly say them, else who = none.
- A disguise is a separate character with the same skin and new clothes. A straw doll that looks like someone is a character too, with yellow skin; it never moves."""


def ask(user, schema, limit):
    for attempt in range(3):
        body = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], "temperature": 0.4 + 0.2 * attempt,
                "max_tokens": limit * (attempt + 1), "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {"type": "json_schema", "json_schema": {"name": "out", "schema": schema}}}
        t = time.time()
        try:
            req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
            r = json.load(urllib.request.urlopen(req, timeout=5400))
            log("llm %.0fs out=%s" % (time.time() - t, r.get("usage", {}).get("completion_tokens")))
            return json.loads(r["choices"][0]["message"]["content"])
        except Exception as e:
            log("llm attempt", attempt + 1, "failed:", e.read().decode()[:300] if hasattr(e, "read") else str(e)[:300])
    raise SystemExit("the model gave no usable answer")


def beats(text):
    """one shot per sentence; long sentences are cut at commas"""
    out = []
    for p in [p.strip() for p in re.split(r"(?<=[.!?;])[ \n]+", text.strip()) if p.strip()]:
        if len(p.split()) <= 22:
            out.append(p)
            continue
        chunks, cur = [], []
        for piece in p.split(", "):
            cur.append(piece)
            if len(" ".join(cur).split()) >= 10:
                chunks.append(", ".join(cur))
                cur = []
        if cur:
            if chunks and len(" ".join(cur).split()) < 5:
                chunks[-1] += ", " + ", ".join(cur)
            else:
                chunks.append(", ".join(cur))
        out += chunks
    return out


def clean(c):
    seen = {"none"} | {s for v in SPOTS.values() for s in v} | set(MOODS)
    for group in ("characters", "objects", "places"):
        for item in c[group]:
            base, k = item["id"], 0
            while item["id"] in seen:
                item["id"] = base + "_" + "bcdefghij"[k]
                k += 1
            seen.add(item["id"])
            if group == "places" and item["id"] != base:
                c["beat_places"] = [item["id"] if b == base else b for b in c["beat_places"]]
    return c


def voice_of(c):
    if c["age"] == "child":
        return "af_sky"
    if c["gender"] == "female":
        return "af_bella"
    return "bm_lewis" if c["age"] == "old" else "am_onyx"


def compile_film(cast, texts, raws):
    """the model's direction -> what the engine renders, with the machine keeping memory from shot to shot"""
    chars = {c["id"]: c for c in cast["characters"]}
    objs = {o["id"]: o for o in cast["objects"]}
    places = {p["id"]: p for p in cast["places"]}
    held, door, soap, down, shots = {}, {}, {}, {}, []
    pid, elapsed = cast["places"][0]["id"], 0.0
    os.makedirs("out", exist_ok=True)
    for n, (text, raw) in enumerate(zip(texts, raws)):
        pid = cast["beat_places"][n] if cast["beat_places"][n] in places else pid
        kind = places[pid]["type"]
        spots = SPOTS[kind]
        first = list(spots)[0]
        speaker, words = raw["line"]["who"], raw["line"]["text"].strip()
        narr = A.speak(text, "bm_george")
        said = A.speak(words, voice_of(chars[speaker])) if speaker in chars and words else None
        talk_at = 0.25 + len(narr) / A.SR + 0.15
        dur = max(3.0, 0.25 + len(narr) / A.SR + 0.45 + (len(said) / A.SR + 0.2 if said is not None else 0))
        frames = int(round(dur * FPS))
        dur = frames / FPS
        pos, events, sounds = {}, [], []

        def crowd(at, me, table):
            k = sum(1 for i, p in table.items() if i != me and i in chars and p["at"] == at)
            if at.startswith("stairs"):
                return [0.0, 0.8 * k]
            return [((k + 1) // 2) * 0.9 * (1 if k % 2 else -1), 0.0]

        def stage(i, at, face="none", mood="neutral"):
            pos[i] = {"at": at, "off": crowd(at, i, pos) if i in chars else [0.55, -0.45], "face": face, "mood": mood}

        for s in raw["staging"]:
            if s["id"] not in pos:
                stage(s["id"], s["at"], s["face"], s["mood"])
            if s["holds"] in objs and s["id"] in chars and s["holds"] not in held:
                held[s["holds"]] = s["id"]
        evs = sorted(raw["events"], key=lambda e: e["t"])
        for who in ([speaker] if speaker in chars else []) + [e["who"] for e in evs]:
            if who not in pos:
                stage(who, first)
        if not any(i in chars for i in pos):
            stage(next(iter(chars)), first)
        present = [i for i in pos if i in chars]
        now = {i: dict(p) for i, p in pos.items()}

        def add(t, **kw):
            kw["t"] = round(t, 2)
            events.append(kw)

        for i in present:
            add(0.0, do="emotion", actor=i, name=pos[i]["mood"])
        for item, who in held.items():
            if who in pos:
                pos.pop(item, None)
                add(0.0, do="attach", prop=item, actor=who, slot="right_hand")
        if door.get(pid):
            add(-1.0, do="door", anim="open", duration=0.1)
        if soap.get(pid):
            add(-5.0, do="spread", duration=1.0)
        for who, stack in down.get(pid, {}).items():
            if who in pos:
                add(-5.0, do="slip", actor=who, stack=stack)

        def holding(who):
            return next((o for o, h in held.items() if h == who), None)

        def walk(who, to, t, fast):
            if to in spots:
                at, off = to, crowd(to, who, now)
            elif to in now and to != who:
                at, off = now[to]["at"], [now[to]["off"][0] - 0.9, now[to]["off"][1]]
            else:
                return
            here = now[who]["at"]
            path = [(off[0], off[1], at)]
            if "stairs_top" in spots:
                foot, head = (0, 0, "stairs_bottom"), (0, 0, "stairs_top")
                if spots[at][2] > 1 and spots[here][2] < 1:
                    path = [foot] + ([] if at == "stairs_top" else [head]) + path
                elif spots[at][2] < 1 and spots[here][2] > 1:
                    path = ([] if here == "stairs_top" else [head]) + [foot] + path
            pts = [(spots[here][0] + now[who]["off"][0], spots[here][1] + now[who]["off"][1], spots[here][2])]
            pts += [(spots[a][0] + x, spots[a][1] + y, spots[a][2]) for x, y, a in path]
            dist = sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
            if dist < 0.4:
                return
            speed = min(4.5, max(3.0 if fast else 1.2, dist / max(dur - t - 0.3, 0.8)))
            add(t, actor=who, do="move", path=[[x, y, pid + "_" + a] for x, y, a in path], speed=round(speed, 2))
            for k in range(int(min(dist / speed, dur - t) / 0.42)):
                sounds.append((t + 0.42 * k, "step"))
            now[who]["at"], now[who]["off"] = at, off

        def take(who, item, t):
            victim = held.get(item)
            if victim == who:
                return
            add(t, actor=who, do="gesture", name="reach" if victim is None else "give", duration=1.2)
            add(t + 0.5, do="attach", prop=item, actor=who, slot="right_hand")
            if victim in present:
                add(t + 0.55, do="emotion", actor=victim, name="surprised")
            held[item] = who
            sounds.append((t + 0.5, "cluck" if "chick" in item or "hen" in item else "pop"))

        def kick(who, t):
            if "door" in spots and who in pos:
                pos[who]["at"], pos[who]["off"], pos[who]["heading"] = "door", [0.0, 0.0], 90
                now[who]["at"], now[who]["off"] = "door", [0.0, 0.0]
            add(t, actor=who, do="gesture", name="kick", duration=0.9)
            add(t + 0.35, do="door", anim="kick", duration=0.15)
            add(t + 0.35, do="camera_shake", amount=0.9, duration=0.4)
            door[pid] = True
            sounds.append((t + 0.35, "kick"))

        def soap_it(who, t):
            add(t, actor=who, do="gesture", name="smear", duration=2.0)
            add(t + 0.2, do="spread", duration=max(1.0, dur - t - 0.6))
            soap[pid] = True
            sounds.extend([(t, "swish"), (t + 0.8, "swish")])

        def slip(who, t):
            fallen = down.setdefault(pid, {})
            add(t, actor=who, do="slip", stack=fallen.setdefault(who, len(fallen)))
            add(t, actor=who, do="gesture", name="flail", duration=1.3)
            add(t, actor=who, do="emotion", name="scared")
            sounds.extend([(t, "slip"), (t + 0.65, "thud")])

        for e in evs:
            who, do, to = e["who"], e["do"], e["to"]
            t = max(0.0, min(1.0, float(e["t"]))) * max(dur - 1.2, 0.0)
            if do in ("walk", "run"):
                walk(who, to, t, do == "run")
            elif do == "face" and to != who and (to in spots or to in pos):
                add(t, actor=who, do="face", target=to if to in chars else pid + "_" + (to if to in spots else pos[to]["at"]))
            elif do in ("wave", "point", "offer", "carry", "reach"):
                add(t, actor=who, do="gesture", name=do, duration=1.2 if do == "reach" else 1.6)
            elif do == "take":
                item = to if to in objs else holding(to) if to in chars else next((o for o in pos if o in objs), None)
                if item:
                    take(who, item, t)
            elif do == "give":
                item = holding(who)
                if item and to in chars:
                    add(t, actor=who, do="gesture", name="give", duration=1.2)
                    add(t + 0.5, do="attach", prop=item, actor=to, slot="right_hand")
                    held[item] = to
            elif do == "drop" and holding(who):
                item = holding(who)
                add(t, do="prop_anim", prop=item, anim="fall", duration=0.8)
                del held[item]
                sounds.append((t + 0.4, "thud"))
            elif do == "spread_soap":
                soap_it(who, t)
            elif do == "kick_door":
                kick(who, t)
            elif do in ("open_door", "close_door"):
                opening = do == "open_door"
                add(t, do="door", anim="open" if opening else "close", duration=0.7 if opening else 0.3)
                door[pid] = opening
                sounds.append((t, "creak") if opening else (t + 0.25, "slam"))
            elif do == "slip":
                slip(who, t)
            elif do in ("nod", "shake_head", "sad", "sneak", "dance"):
                clip = {"nod": "agree", "shake_head": "headshake", "sad": "sad_pose", "sneak": "sneak_pose", "dance": "samba"}[do]
                add(t, actor=who, do="clip", clip=clip, loop=do == "dance")
                if do in ("sad", "sneak"):
                    add(t, actor=who, do="emotion", name="sad" if do == "sad" else "sly")
            elif do == "laugh":
                add(t, actor=who, do="emotion", name="laughing")
            elif do == "mood" and to in MOODS:
                add(t, actor=who, do="emotion", name=to)
        # the machine reads the sentence too: an action it names must happen
        low = text.lower()
        did = {e.get("name") or e.get("anim") or e["do"] for e in events}
        ground = [w for w in present if now[w]["at"] not in ("roof", "roof_edge")]
        if re.search("slipped|slips| fell", low) and "slip" not in did:
            for k, w in enumerate(ground[:4]):
                slip(w, dur * 0.35 + 0.4 * k)
        if "kick" in low and "kick" not in did and ground:
            kick(ground[0], 0.8)
        if "soap" in low and "spread" not in did and not soap.get(pid) and present:
            soap_it(present[0], 0.6)
        if re.search("snatch|robbed|stole", low) and held:
            item = next(iter(held))
            taker = next((w for w in present if w != held[item]), None)
            if taker:
                take(taker, item, dur * 0.4)
        fallers = [e["actor"] for e in events if e["do"] == "slip" and e["t"] >= 0]
        if "stairs_bottom" in spots:
            for k, w in enumerate(fallers):
                pos[w].update(at="stairs_bottom", off=[0.0, 1.5 + 0.7 * k], face="stairs_top", heading=None)
                events[:] = [e for e in events if not (e.get("actor") == w and e["do"] == "move")]
        moving = any(e["do"] == "move" for e in events)
        cam = dict(raw["camera"])
        target = cam["target"]
        if target in spots:
            target = pid + "_" + target
        elif target not in pos:
            target = present[0]
        if fallers:
            target, cam["framing"] = present[:4] if len(present) > 1 else present[0], "wide"
        elif len(present) > 1 and cam["framing"] not in ("close", "extreme_close"):
            target = present[:4]
            if cam["framing"] == "medium":
                cam["framing"] = "medium_wide"
        elif len(present) == 1 and not moving and target in chars and cam["framing"] in ("medium", "medium_wide"):
            cam["framing"] = "close"
        if moving and cam["framing"] in ("close", "extreme_close", "medium"):
            cam["framing"] = "medium_wide"
        if any(e["do"] == "spread" and e["t"] >= 0 for e in events):
            cam["framing"] = "wide"
        cam["target"], cam["azimuth"] = target, -90 + SIDES[cam["side"]]
        staging = []
        for i, p in pos.items():
            at = pid + "_" + p["at"]
            if i not in chars:
                staging.append({"prop": i, "at": at, "offset": p["off"], "heading": 0})
                continue
            face = p["face"]
            if p.get("heading") is not None:
                heading = p["heading"]
            elif face in chars and face in pos and face != i:
                heading = "toward:" + face
            elif face in spots and face != p["at"]:
                heading = "toward:" + pid + "_" + face
            else:
                heading = -90
            staging.append({"actor": i, "at": at, "offset": p["off"], "heading": heading, "clip": "idle"})
        if said is not None:
            add(talk_at, do="talk", actor=speaker, env=A.envelope(said, FPS), fps=FPS)
        sid = "s%02d" % (n + 1)
        track = A.bed(dur, kind != "room", elapsed)
        A.place(track, narr, 0.25)
        if said is not None:
            A.place(track, said, talk_at)
        for t, name in sounds:
            A.place(track, A.effect(name), t)
        A.save("out/%s.wav" % sid, track)
        log("audio %s: narration %.1fs peak %.2f, character line: %s" % (sid, len(narr) / A.SR, abs(narr).max(), said is not None))
        elapsed += dur
        events.sort(key=lambda e: e["t"])
        shots.append({"id": sid, "setting": pid, "look": "bright_noon", "duration": dur, "camera": cam, "staging": staging, "events": events})
    people = [{"id": c["id"], "kind": "character", "model": "xbot", "height_m": max(0.9, min(2.1, float(c["height_m"]))), "look": c} for c in cast["characters"]]
    things = []
    for o in cast["objects"]:
        parts = [dict(p, pos=[max(-4, min(4, v)) for v in p["pos"]], size=[max(0.02, min(4, v)) for v in p["size"]]) for p in o["parts"]]
        things.append({"id": o["id"], "kind": "prop", "gen": "parts", "params": {"parts": parts}})
    return {"title": "generated", "seed": 11, "places": places, "assets": people + things, "shots": shots}


def direct(story):
    texts = beats(story)
    numbered = "\n".join("%d. %s" % (i + 1, t) for i, t in enumerate(texts))
    cast = clean(ask("STORY: %s\n\nThe film has these %d sentences, one shot each:\n%s\n\nCast it. characters: every person, each clearly different, dressed for the story's time and place. objects: every thing the story needs, built from simple shapes (pos = centre of the part, z up from the ground, size in metres; a chicken is about 0.35 long and 0.4 high). places: only those needed. beat_places: the place id for each sentence in order." % (story, len(texts), numbered), cast_schema(len(texts)), 5000))
    log("CAST", json.dumps(cast))
    who = ", ".join("%s (%s %s, %s, %s)" % (c["id"], c["age"], c["gender"], c["outfit"], c["headwear"]) for c in cast["characters"])
    things = ", ".join(o["id"] for o in cast["objects"])
    places = {p["id"]: p["type"] for p in cast["places"]}
    raws, before, pid = [], "nothing yet", cast["places"][0]["id"]
    for i, text in enumerate(texts):
        pid = cast["beat_places"][i] if cast["beat_places"][i] in places else pid
        raw = ask("STORY: %s\n\nPEOPLE: %s\nOBJECTS: %s\nPrevious shot: %s\nSentence %d of %d: %s\nThis shot is in '%s' (%s). Direct it." % (story, who, things, before, i + 1, len(texts), text, pid, places[pid]), shot_schema(cast, places[pid]), 700)
        raws.append(raw)
        before = ", ".join("%s at %s holding %s" % (s["id"], s["at"], s["holds"]) for s in raw["staging"])
        log("SHOT", i + 1, json.dumps(raw))
        json.dump({"beats": texts, "cast": cast, "shots": raws}, open("llm_raw.json", "w"))
    return texts, cast, raws


def main():
    if sys.argv[1] == "--replay":
        saved = json.load(open(sys.argv[2]))
        texts, cast, raws = saved["beats"], saved["cast"], saved["shots"]
        json.dump(saved, open("llm_raw.json", "w"))
    else:
        texts, cast, raws = direct(open(sys.argv[1]).read().strip())
    movie = compile_film(cast, texts, raws)
    json.dump(movie, open("story_gen.json", "w"), indent=1)
    done, problems = [], {}
    for sh in movie["shots"]:
        sid = sh["id"]
        r = subprocess.run([sys.executable, "director.py", "--", "--story", "story_gen.json", "--lib", "library", "--models", "models",
                            "--out", "out", "--fps", str(FPS), "--size", "640x360", "--shots", sid], capture_output=True, text=True)
        if r.returncode or not os.path.isdir("out/" + sid):
            problems[sid] = (r.stderr or r.stdout)[-1200:]
            log("RENDER FAILED", sid, problems[sid])
            continue
        for w, (off, total) in json.load(open("out/report.json")).get("checks", {}).get(sid, {}).items():
            if total and off / total > 0.5:
                log(sid, w, "is outside the picture", off, "of", total)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", "out/%s/f_%%04d.png" % sid, "-i", "out/%s.wav" % sid,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "21", "-c:a", "aac", "-b:a", "128k", "-shortest", "out/%s.mp4" % sid], check=True)
        done.append(sid)
        log("RENDERED", sid)
    open("out/list.txt", "w").write("".join("file '%s.mp4'\n" % s for s in done))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "out/list.txt", "-c", "copy", "out/story.mp4"], check=True)
    json.dump({"problems": problems}, open("out/report.json", "w"), indent=1)
    log("DONE", len(done), "of", len(movie["shots"]), "shots")


if __name__ == "__main__":
    main()
