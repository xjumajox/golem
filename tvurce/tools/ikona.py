#!/usr/bin/env python3
"""Vyrobí mac/ikona.png (1024×1024, průhledné rohy, stín) z mac/ikona-original.png.

    python3 tools/ikona.py

Originál je čtvercová grafika s rámečkem uvnitř. macOS očekává zaoblenou ikonu uprostřed
plátna 1024×1024 s okrajem (motiv 824 px) a jemným stínem. Zaoblení odpovídá rámečku v grafice.
Nástroj build-mac.sh z výsledné ikona.png vyrobí všechny velikosti pro AppIcon.icns.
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
art = art.crop(box).resize((824, 824), Image.LANCZOS)

canvas = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
shadow = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
shadow_mask = art.getchannel("A").point(lambda v: v * 150 // 255)
shadow.paste((0, 0, 0, 255), (100, 100 + 12), shadow_mask)
shadow = shadow.filter(ImageFilter.GaussianBlur(16))
canvas = Image.alpha_composite(canvas, shadow)
canvas.alpha_composite(art, (100, 100))
canvas.save(dst, optimize=True)
print("zapsáno", os.path.normpath(dst), canvas.size, canvas.mode)
