import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter
RAW = '/home/claude/canvas/nasa/raw/'; OUT = '/home/claude/canvas/nasa/out/'
COOL = np.array([0.78, 0.62, 0.44]); WARM = np.array([0.96, 0.58, 0.28]); DEEP = np.array([0.42, 0.25, 0.13])

def grade(im, black=0.05, gamma=1.0, gain=1.3, warm_bias=0.5, white=1.0):
    a = np.asarray(im.convert('RGB'), dtype=np.float32) / 255
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    L = 0.299 * R + 0.587 * G + 0.114 * B
    sat = a.max(-1) - a.min(-1)
    warm = np.clip((R - B) * 1.6 + warm_bias, 0, 1)[..., None]
    Lc = (np.clip((L - black) / (1 - black), 0, 1) ** gamma)[..., None]
    tint = COOL * (1 - warm) + WARM * warm
    tint = DEEP * (1 - Lc) + tint * Lc                       # shadows sit in deep violet, not grey
    col = tint * Lc * gain
    hi = np.clip((Lc - 0.62) / 0.38, 0, 1) ** 1.4             # cores and stars burn to white
    star = (np.clip(1 - sat * 2.2, 0, 1) * np.clip((L - 0.55) * 3, 0, 1))[..., None]
    w = np.maximum(hi * white, star)
    col = col * (1 - w) + w * np.array([1.0, 0.96, 0.90])
    return np.clip(col, 0, 1)

def blob(h, w, seed, inner=0.5, outer=1.0, rough=0.28):
    rng = np.random.default_rng(seed)
    n = gaussian_filter(rng.standard_normal((h, w)).astype(np.float32), min(h, w) / 14); n = n / np.abs(n).max()
    yy, xx = np.mgrid[0:h, 0:w]; r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)) + n * rough
    t = np.clip((outer - r) / (outer - inner), 0, 1)
    return (t * t * (3 - 2 * t))[..., None]

def save(a, name, q=84):
    Image.fromarray((a * 255 + 0.5).astype(np.uint8)).save(OUT + name, quality=q, optimize=True, progressive=True)

# Hero: Webb's Cosmic Cliffs. Stars above for the headline, cliffs below; the bottom falls away to black.
im = Image.open(RAW + 'carina_orig.png')
a = grade(im, black=0.04, gamma=1.05, gain=1.35, warm_bias=0.45)
h, w = a.shape[:2]; y = np.linspace(0, 1, h)[:, None, None]
a *= np.clip((1 - y) / 0.2, 0, 1) ** 1.2
save(a, 'cliffs.jpg', 86)

# Orion: Spitzer and Hubble.
im = Image.open(RAW + 'PIA01322.jpg').resize((1500, 1500), Image.LANCZOS)
a = grade(im, black=0.10, gamma=1.3, gain=1.05, warm_bias=0.35, white=0.45) * blob(1500, 1500, 3, 0.45, 1.0)
save(a, 'orion.jpg', 82)

# Lagoon: Hubble.
im = Image.open(RAW + 'GSFC_20171208_Archive_e000671.jpg')
a = grade(im, black=0.06, gamma=1.2, gain=1.1, warm_bias=0.4, white=0.45); a = a * blob(a.shape[0], a.shape[1], 8, 0.5, 1.0, 0.22)
save(a, 'lagoon.jpg', 82)

# Globular cluster: Hubble. Mostly stars.
im = Image.open(RAW + 'GSFC_20171208_Archive_e000191.jpg')
a = grade(im, black=0.10, gamma=1.3, gain=1.2, warm_bias=0.3); a = a * blob(a.shape[0], a.shape[1], 21, 0.35, 1.0, 0.15)
save(a, 'cluster.jpg', 80)

import os
sheet = Image.new('RGB', (1600, 1000), 'black'); x = 0
for n in ['cliffs.jpg', 'orion.jpg', 'lagoon.jpg', 'cluster.jpg']:
    i = Image.open(OUT + n); print(n, i.size, os.path.getsize(OUT + n) // 1024, 'KB')
sheet.paste(Image.open(OUT + 'cliffs.jpg').resize((1000, 579)), (0, 0)); 
for k, n in enumerate(['orion.jpg', 'lagoon.jpg', 'cluster.jpg']):
    i = Image.open(OUT + n); i.thumbnail((520, 420)); sheet.paste(i, (k * 530, 580))
sheet.save('/home/claude/canvas/nasa/graded.jpg', quality=85)
