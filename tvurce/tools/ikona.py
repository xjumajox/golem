#!/usr/bin/env python3
"""Vyrobí ikony aplikace z mac/ikona-original.png:
  • mac/ikona.png  – 1024×1024, průhledné rohy, stín (macOS)
  • win/ikona.ico  – 256…16 px (Windows)
  • ../web/ikona.png – 192 px (favicon webu)

    python3 tools/ikona.py

Originál je čtvercová grafika s rámečkem uvnitř. macOS očekává zaoblenou ikonu uprostřed
plátna 1024×1024 s okrajem (motiv 824 px) a jemným stínem. Zaoblení odpovídá rámečku v grafice.
Nástroj build-mac.sh z ikona.png vyrobí všechny velikosti pro AppIcon.icns, tools/winres.sh
z ikona.ico prostředky pro Windows.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "..", "mac", "ikona-original.png")
dst = os.path.join(here, "..", "mac", "ikona.png")

img = Image.open(src).convert("RGB")
W = img.size[0]
if img.size[0] != img.size[1]:
    sys.exit("originál musí být čtvercový")

# Zaoblený čtverec těsně kolem zářivého rámečku (hodnoty pro grafiku 1254 px, přepočtené na její šířku).
k = W / 1254
inset, radius = 6 * k, 294 * k
ss = 4  # vyhlazení hran
mask = Image.new("L", (W * ss, W * ss), 0)
ImageDraw.Draw(mask).rounded_rectangle(
    (inset * ss, inset * ss, (W - inset) * ss - 1, (W - inset) * ss - 1), radius * ss, fill=255)
mask = mask.resize((W, W), Image.LANCZOS)

art = img.copy()
art.putalpha(mask)
box = (int(inset), int(inset), int(W - inset), int(W - inset))
icon_art = art.crop(box)  # zaoblený čtverec bez okrajů (pro Windows)
art = icon_art.resize((824, 824), Image.LANCZOS)

# Windows: ikona programu (.ico s více velikostmi) – bez okraje a stínu, ty tam dělá Windows sám.
win_dst = os.path.join(here, "..", "win", "ikona.ico")
os.makedirs(os.path.dirname(win_dst), exist_ok=True)
icon_art.resize((256, 256), Image.LANCZOS).save(
    win_dst, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
print("zapsáno", os.path.normpath(win_dst))

# Web: favicon a ikona pro záložky (bez okraje, ať je v záložce co nejvíc vidět).
web_dst = os.path.join(here, "..", "..", "web", "ikona.png")
icon_art.resize((192, 192), Image.LANCZOS).save(web_dst, optimize=True)
print("zapsáno", os.path.normpath(web_dst))

canvas = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
shadow = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
shadow_mask = art.getchannel("A").point(lambda v: v * 150 // 255)
shadow.paste((0, 0, 0, 255), (100, 100 + 12), shadow_mask)
shadow = shadow.filter(ImageFilter.GaussianBlur(16))
canvas = Image.alpha_composite(canvas, shadow)
canvas.alpha_composite(art, (100, 100))
canvas.save(dst, optimize=True)
print("zapsáno", os.path.normpath(dst), canvas.size, canvas.mode)
