#!/usr/bin/env python3
"""Vloží do .htaccess přesměrování na hlavní adresu webu https://golem.bein.cz/.

    htaccess-presmerovani.py STÁVAJÍCÍ_HTACCESS > NOVÝ_HTACCESS

Složka webu je na serveru jedna a vidět je na dvou adresách: golem.bein.cz (hlavní) a bein.cz/golem/
(stará). Všechno, co nepřišlo na golem.bein.cz, se trvale (301) přesměruje na stejnou cestu tam;
starší aplikace Golem Tvůrce i staré odkazy tak dál fungují. Ostatní obsah stávajícího .htaccess
zůstane beze změny, náš blok se jen nahradí (mezi značkami BEGIN/END) a dá se na začátek.
"""
import sys

ZACATEK = "# BEGIN golem.bein.cz – přesměrování (spravuje vydání Golem OS, ručně neupravovat)"
KONEC = "# END golem.bein.cz"
BLOK = f"""{ZACATEK}
<IfModule mod_rewrite.c>
RewriteEngine On
RewriteCond %{{HTTP_HOST}} !^golem\\.bein\\.cz$ [NC]
RewriteRule ^(.*)$ https://golem.bein.cz/$1 [R=301,L]
</IfModule>
{KONEC}
"""


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        stavajici = open(sys.argv[1], encoding="utf-8").read()
    except FileNotFoundError:
        stavajici = ""
    radky, uvnitr = [], False
    for r in stavajici.splitlines():
        if r.strip() == ZACATEK:
            uvnitr = True
        elif r.strip() == KONEC:
            uvnitr = False
        elif not uvnitr:
            radky.append(r)
    zbytek = "\n".join(radky).strip("\n")
    sys.stdout.write(BLOK + ("\n" + zbytek + "\n" if zbytek else ""))


main()
