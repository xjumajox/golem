#!/usr/bin/env python3
"""Doplní číslo sestavení do odkazů na web.css a web.js (a do dalších stránek webu).

Server posílá CSS a JS s platností několik hodin (cache-control: max-age=14400). Kdyby se adresa po vydání
nezměnila, návštěvník, který web nedávno viděl, by dostal nové HTML se starým stylem a skriptem a stránka by
byla rozbitá. Proto mají odkazy tvar web.css?v=__SESTAVENI__ a tady se zástupný text nahradí číslem sestavení.

Použití: scripts/oznacit-web.py SLOŽKA_VYDÁNÍ ČÍSLO_SESTAVENÍ
"""
import pathlib
import sys

STRANKY = ("index.html", "styleguide.html")
ZASTUPNY = "__SESTAVENI__"


def main(argv):
    if len(argv) != 3 or not argv[2].strip():
        sys.exit(__doc__)
    root, cislo = pathlib.Path(argv[1]), argv[2].strip()
    for name in STRANKY:
        p = root / name
        text = p.read_text(encoding="utf-8")
        if ZASTUPNY not in text:
            if f"web.css?v={cislo}" in text:  # už označeno stejným číslem (vydat.sh i workflow)
                print(f"již označeno {p} ({cislo})")
                continue
            sys.exit(f"{p}: chybí {ZASTUPNY}, odkazy na CSS a JS by zůstaly bez čísla sestavení")
        p.write_text(text.replace(ZASTUPNY, cislo), encoding="utf-8")
        print(f"označeno {p} ({cislo})")


if __name__ == "__main__":
    main(sys.argv)
