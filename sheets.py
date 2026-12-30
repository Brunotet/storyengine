import glob
import os

from PIL import Image, ImageDraw

os.makedirs('/tmp/pv/shot', exist_ok=True)
shots = []
for d in sorted(glob.glob('out/*/')):
    f = sorted(glob.glob(d + 'f_*.png'))
    if f:
        shots.append((os.path.basename(d.rstrip('/')), f))


def frame(f, k, n, w, h):
    return Image.open(f[round(k * (len(f) - 1) / (n - 1))]).convert('RGB').resize((w, h))


def label(img, xy, text):
    dr = ImageDraw.Draw(img)
    dr.rectangle((xy[0], xy[1], xy[0] + 8 + 6 * len(text), xy[1] + 14), fill=(0, 0, 0))
    dr.text((xy[0] + 4, xy[1] + 2), text, fill=(255, 255, 0))


for g in range(0, len(shots), 3):
    part = shots[g:g + 3]
    sheet = Image.new('RGB', (1440, 270 * len(part)), (255, 0, 255))
    for r, (n, f) in enumerate(part):
        for k in range(3):
            sheet.paste(frame(f, k, 3, 478, 268), (k * 480, r * 270))
        label(sheet, (0, r * 270), n + ' ' + str(len(f)) + 'f')
    sheet.save('/tmp/pv/grid%d.jpg' % (g // 3 + 1), quality=80)
