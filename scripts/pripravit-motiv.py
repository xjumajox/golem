#!/usr/bin/env python3
"""Z grafického manuálu (GOLEM_OS_Handoff) připraví podklady motivu do nix/motiv/.

    python3 scripts/pripravit-motiv.py /cesta/GOLEM_OS_Handoff

Do repozitáře se dávají jen potřebné, zmenšené soubory (ne celý manuál):
  • barvy/        – schémata Plasma GolemObsidian a GolemDaylight, tokens.json
  • tapety/       – tapeta Golem (3 velikosti) a klidná tapeta
  • ikony/        – znak šému (SVG), ikona aplikace (PNG)
  • plymouth/     – snímky bootovací animace: samotný Golem bez textu a bez procent
                    (z awakening.gif; manuál výslovně zakazuje v initrd falešný postup a tvrzení o AI)
"""
import os
import shutil
import sys

import numpy as np
from PIL import Image, ImageFilter

src = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nix", "motiv")
A = os.path.join(src, "assets")


def put(rel_src, rel_dst):
    dst = os.path.join(out, rel_dst)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(os.path.join(src, rel_src), dst)
    print("  ", rel_dst)


print("barvy a značka")
put("theme/GolemObsidian.colors", "barvy/GolemObsidian.colors")
put("theme/GolemDaylight.colors", "barvy/GolemDaylight.colors")
put("theme/tokens.json", "barvy/tokens.json")
put("assets/brand/shem.svg", "ikony/shem.svg")
put("assets/icons/golem-installer-256.png", "ikony/golem-256.png")
put("assets/icons/golem-installer-64.png", "ikony/golem-64.png")

print("tapety")
for n in ("1920x1080", "2560x1440", "3840x2160"):
    put(f"assets/wallpapers/golem-{n}.jpg", f"tapety/golem-{n}.jpg")
put("assets/wallpapers/quiet-1920x1080.png", "tapety/quiet-1920x1080.png")
put("assets/wallpapers/quiet-3840x2160.png", "tapety/quiet-3840x2160.png")

print("bootovací animace (Plymouth)")
BG = (5, 7, 13)            # barva pozadí, která plynule navazuje na okraje snímků
BOX = (80, 0, 470, 540)    # výřez s Golemem (bez textu a pruhu průběhu napravo)
FADE = 56                  # šířka měkkého okraje v pixelech
KEYS = list(range(0, 96, 4)) + [95]
gif = Image.open(os.path.join(A, "boot", "awakening.gif"))
w, h = BOX[2] - BOX[0], BOX[3] - BOX[1]
yy, xx = np.mgrid[0:h, 0:w]
edge = np.minimum.reduce([xx, w - 1 - xx, yy, h - 1 - yy]).astype(float)
t = np.clip(edge / FADE, 0, 1)
alpha = (t * t * (3 - 2 * t))[:, :, None]  # smoothstep
pd = os.path.join(out, "plymouth")
shutil.rmtree(pd, ignore_errors=True)
os.makedirs(pd)
total = 0
for n, i in enumerate(KEYS):
    gif.seek(i)
    crop = np.asarray(gif.convert("RGB").crop(BOX)).astype(float)
    img = crop * alpha + np.array(BG, dtype=float) * (1 - alpha)
    im = Image.fromarray(img.round().astype("uint8"))
    q = im.quantize(colors=112, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
    name = os.path.join(pd, f"f{n:02d}.png")
    q.save(name, optimize=True)
    total += os.path.getsize(name)
print(f"   {len(KEYS)} snímků, {total/1e6:.2f} MB, {w}x{h}")
shutil.copyfile(os.path.join(src, "assets", "icons", "golem-installer-64.png"), os.path.join(pd, "logo.png"))
print("hotovo")
