#!/usr/bin/env python3
"""build_library: bake every animation found in rigged models into portable POSE CLIPS (JSON).

A pose clip = per-frame local bone rotations + hips movement (metres, in the character's own right/forward/up frame)
+ the nominal speed of a locomotion cycle. Clips baked on one Mixamo-skeleton character play correctly on any other
Mixamo-skeleton character (verified Xbot -> Soldier). Robot rigs keep their own clips.

Run in headless Blender (pip install bpy, Python 3.11):
    python build_library.py -- --models models/ --out library/
Drop more rigged .glb/.fbx files (for example Mixamo downloads) into models/ and run again: they are added.
Clips made from VIDEO go into the same library/clips folder.
"""
import json
import math
import os
import re
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = {"--models": "models", "--out": "library"}
for i in range(0, len(argv) - 1, 2):
    opt[argv[i]] = argv[i + 1]
OUT = opt["--out"]
os.makedirs(os.path.join(OUT, "clips"), exist_ok=True)
FPS = 24
FAMILIES = {"Xbot": "mixamo", "Soldier": "mixamo", "Michelle": "mixamo", "RobotExpressive": "robot"}
LOOP_HINTS = ("idle", "walk", "run", "sneak", "dance", "samba", "walking", "running", "standing", "sitting")


def strip_prefix(n):
    return n.split(":")[-1]


def body_frame(arm):
    """The character's own right / forward / up unit vectors in world space (rig-independent)."""
    mw = arm.matrix_world
    la = next((pb for pb in arm.pose.bones if pb.name.endswith("LeftArm")), None)
    ra = next((pb for pb in arm.pose.bones if pb.name.endswith("RightArm")), None)
    if la is None or ra is None:
        return Vector((1, 0, 0)), Vector((0, -1, 0)), Vector((0, 0, 1))
    right = (mw @ ra.bone.head_local) - (mw @ la.bone.head_local)
    right.z = 0
    right.normalize()
    up = Vector((0, 0, 1))
    return right, up.cross(right), up


index = {"clips": {}}
for fn in sorted(os.listdir(opt["--models"])):
    stem, ext = os.path.splitext(fn)
    if ext.lower() not in (".glb", ".gltf", ".fbx"):
        continue
    family = FAMILIES.get(stem, "mixamo")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    path = os.path.join(opt["--models"], fn)
    before = set(bpy.data.objects)
    if ext.lower() == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    else:
        bpy.ops.import_scene.gltf(filepath=path, bone_heuristic="TEMPERANCE")
    arm = next((o for o in bpy.data.objects if o not in before and o.type == "ARMATURE"), None)
    if arm is None:
        print("skip (no armature):", fn)
        continue
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    acts = []
    if arm.animation_data:
        for tr in arm.animation_data.nla_tracks:
            for st in tr.strips:
                if st.action and st.action not in acts:
                    acts.append(st.action)
        if arm.animation_data.action and arm.animation_data.action not in acts:
            acts.append(arm.animation_data.action)
    print(f"== {fn}: family={family} bones={len(arm.pose.bones)} actions={[a.name for a in acts]}")
    hips = next((pb for pb in arm.pose.bones if strip_prefix(pb.name) == "Hips"), None)
    mw = arm.matrix_world
    hips_h = (mw @ hips.bone.head_local).z if hips else 1.0
    bones = [pb.name for pb in arm.pose.bones]
    idx = {strip_prefix(b): i for i, b in enumerate(bones)}
    bpy.context.view_layer.update()
    for act in acts:
        arm.animation_data.use_nla = False
        arm.animation_data.action = act
        f0, f1 = int(math.floor(act.frame_range[0])), int(math.ceil(act.frame_range[1]))
        step = max(1, round(sc.render.fps / FPS))
        q_frames, hips_loc, other_loc, foot_rel = [], [], [], []
        for f in range(f0, f1 + 1, step):
            sc.frame_set(f)
            bpy.context.view_layer.update()
            q_frames.append([list(pb.rotation_quaternion) for pb in arm.pose.bones])
            other_loc.append([list(pb.location) for pb in arm.pose.bones])
            if hips:
                d = (mw @ hips.head) - (mw @ hips.bone.head_local)
                rt, fw, upv = body_frame(arm)
                hips_loc.append([d.dot(rt), d.dot(fw), d.dot(upv)])
                if family == "mixamo":
                    hp = mw @ hips.head
                    foot_rel.append([(mw @ arm.pose.bones[idx[s]].head) - hp for s in ("LeftFoot", "RightFoot")])
        n = len(q_frames)
        name = re.sub(r"[^a-z0-9]+", "_", act.name.lower().replace(".001", "")).strip("_")
        speed = 0.0                        # nominal locomotion speed: how fast the stance foot slides back relative to the hips
        if family == "mixamo" and n > 4:
            slides = []
            for k in range(1, n):
                zs = [v.z for v in foot_rel[k]]
                for s in (0, 1):
                    if zs[s] <= min(zs) + 0.03:
                        slides.append(abs(foot_rel[k][s].y - foot_rel[k - 1][s].y) * FPS)
            speed = float(sorted(slides)[len(slides) // 2]) if slides else 0.0
        key = f"{family}/{name}"
        if key in index["clips"] and stem != "Xbot" and family == "mixamo":
            continue                        # same-named Mixamo clip already baked (Xbot is the reference)
        data = {"name": name, "family": family, "fps": FPS, "frames": n, "duration": round(n / FPS, 3),
                "loop": any(h in name for h in LOOP_HINTS), "bones": [strip_prefix(b) if family == "mixamo" else b for b in bones],
                "bone_prefix": ("mixamorig:" if family == "mixamo" else ""), "hips_height": round(hips_h, 4), "speed": round(speed, 2),
                "q": [[[round(c, 5) for c in q] for q in fq] for fq in q_frames],
                "hips_loc": [[round(c, 5) for c in h] for h in hips_loc], "hips_frame": "right_forward_up_metres",
                "loc": ([[[round(c, 5) for c in l] for l in fl] for fl in other_loc] if family != "mixamo" else None),
                "source": f"{fn}:{act.name}", "root": None}
        json.dump(data, open(os.path.join(OUT, "clips", f"{family}__{name}.json"), "w"))
        index["clips"][key] = {"family": family, "name": name, "duration": data["duration"], "loop": data["loop"], "speed": data["speed"], "source": data["source"]}
        print(f"   baked {key:34s} {n:3d} frames  {n / FPS:4.1f}s  loop={data['loop']}  speed={data['speed']} m/s")

json.dump(index, open(os.path.join(OUT, "index.json"), "w"), indent=1)
print("library clips:", len(index["clips"]))
