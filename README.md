# storyengine

Text -> animation machine built only from free tools (Blender headless via `pip install bpy`, free CC0 rigged models, MediaPipe, ffmpeg).

```
script text --(LLM, any OpenAI-compatible server; schema-constrained JSON)--> shot list
shot list   --(director.py, headless Blender)--> frames --(ffmpeg)--> film
```

## What is in the box

- `build_library.py` bakes every animation in the rigged models (`models/`) into portable pose clips (`library/clips/*.json`).
  Mixamo-skeleton clips play on ANY Mixamo-skeleton character (verified Xbot -> Soldier). Drop your own Mixamo `.fbx/.glb` into `models/`, run again.
- `props.py` procedural generators (mountain, treasure hall, flower, hat, door, sheep...). Unknown nouns become a labelled block and are
  listed in `report.json` (`missing_assets`) so a text-to-3D model can build them later without touching the shot list.
- `director.py` turns a shot list into frames: characters, clip playback and crossfades, paths and heading, flocks, attachments (hat, flower),
  door slams, falling objects, semantic cameras (framing / side / angle / move), line-of-sight clearing, preview (Workbench) or final (Cycles).
- `story_shepherd.json` a complete example shot list (the fairy tale of the shepherd and the blue flower).
- `.github/workflows/render.yml` run everything on GitHub (CPU preview): Actions -> render-story -> Run workflow.

## Shot list (what the LLM writes)

`assets` (characters, props, flocks) + `shots`; each shot has `setting`, `look`, `duration`, a semantic `camera`, `staging` (who/what is where,
using named anchors such as `trail_mid`, `flower_spot`, `hall_center`, `exit_door`) and timed `events`
(`move`, `face`, `clip`, `follow`, `attach`, `prop_anim`, `appear`, `camera_shake`). Every shot is a pure function of time, so shots render
independently, in any order, on any machine.

## Run locally

```bash
pip install -r requirements.txt        # needs Python 3.11 and ffmpeg
python build_library.py -- --models models --out library
python director.py -- --story story_shepherd.json --lib library --models models --out out --fps 12 --size 640x360
```

Models: Xbot.glb, Soldier.glb, Michelle.glb and RobotExpressive.glb from the three.js repo (examples/models/gltf).
Check each model's licence before commercial use (RobotExpressive is CC0).

## Honest limits

Preview renders are flat-shaded (Workbench). The cinematic look is the Cycles engine (`--engine cycles`), meant for a GPU (Kaggle).
Characters are free mannequin-style models; swap in any Mixamo character for a different look.
