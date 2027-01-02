s = open('proof_char.py').read()
i = s.index('zips = list(dict.fromkeys(zips))')
j = s.index('    try:\n        t = time.time()\n        zipfile')
s = s[:i] + '''want = ("system_assets", "faceunits01", "visemes", "shirts01_cc0", "pants01_cc0", "shoes01_cc0", "suits01_cc0")
zips = [z for z in dict.fromkeys(zips) if "files1." in z and any(w in z for w in want)]
if not any("system_assets" in z for z in zips):
    zips.insert(0, "https://files1.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip")
log("zips", zips)
for z in zips:
''' + s[j:]
k = s.index('# cinematic light, lens and depth of field')
s = s[:k] + '''# feelings: the face units are shape keys on the skin
units = glob.glob(os.path.join(data, "**", "*.target*"), recursive=True)
faces = [u for u in units if re.search("jaw|brow|mouth|eye|nose|cheek", os.path.basename(u), re.I) and "faceunit" in u.lower()]
if not faces:
    faces = [u for u in units if re.search("browDown|mouthFrown|jawOpen|eyeSquint|noseSneer", os.path.basename(u), re.I)]
log("face units", len(faces), [os.path.basename(u) for u in faces][:12])
log("load_target", inspect.signature(TargetService.load_target))
for word, weight in (("browDown", 1.0), ("mouthFrown", 0.8), ("eyeSquint", 0.5), ("noseSneer", 0.6), ("jawOpen", 0.2)):
    for u in faces:
        if word.lower() in os.path.basename(u).lower():
            try:
                TargetService.load_target(mesh, u, weight=weight)
                log("expression", os.path.basename(u))
            except Exception as e:
                log("expression failed", e)

''' + s[k:]
open('proof_char.py', 'w').write(s)
compile(s, 'proof_char.py', 'exec')
