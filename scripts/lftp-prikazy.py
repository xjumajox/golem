#!/usr/bin/env python3
"""Sestaví příkazy pro lftp, které nahrají vydání na server a nepřenášejí zbytečně velké části obrazu.

    lftp-prikazy.py dist/golem/manifest.json zive-manifest.json [--vse | --bez-obrazu] > prikazy.lftp

Obraz je rozdělený na části (manifest.json: obraz.casti[] s velikostí a SHA-256). Část, která je
v živém manifestu na serveru stejná (adresa, velikost i SHA-256), se nenahrává; změněné nebo nové
části se nahrají příkazem put. Chybí-li živý manifest (první vydání, nedostupný server) nebo je
zadáno --vse, nahraje se všechno. Pořadí: nejdřív změněné části, aplikace a web, pak manifest.json
a až potom se z obraz/ smažou soubory, které v novém manifestu nejsou (staré části). Server tak
po celou dobu nahrávání ukazuje na úplné vydání. Aplikace a web jsou malé, nahrávají se vždy.

--bez-obrazu: vydání jen webu a aplikací, obraz na serveru zůstává. Složky obraz/ se příkazy vůbec
nedotknou (nic se nenahraje ani nesmaže) a nový manifest musí mít stejné části jako ten na serveru.
"""
import json
import os
import sys


def casti(path):
    """Slovník adresa → (velikost, sha256) z manifestu; prázdný, když soubor chybí nebo je vadný."""
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        return {c["url"]: (c["velikost"], c["sha256"]) for c in m["obraz"]["casti"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def regex(nazev):
    # Tečka v hranaté závorce, ať regulární výraz nepotřebuje zpětná lomítka (lftp je zpracovává po svém).
    return "^" + nazev.replace(".", "[.]") + "$"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    vse = "--vse" in sys.argv
    bez_obrazu = "--bez-obrazu" in sys.argv
    if len(args) != 2:
        sys.exit(__doc__)
    novy_path, zivy_path = args
    dist = os.path.dirname(novy_path)
    nove, zive = casti(novy_path), ({} if vse else casti(zivy_path))
    if not nove:
        sys.exit("v novém manifestu nejsou části obrazu")

    if bez_obrazu:
        if casti(zivy_path) != nove:
            sys.exit("--bez-obrazu: části obrazu v novém manifestu nesouhlasí se serverem, nic nenahrávám")
        print("Obraz zůstává na serveru beze změny, nahraju jen web, aplikace a manifest.", file=sys.stderr)
        print("set ssl:verify-certificate yes")
        print("set cmd:fail-exit yes")
        print(f"mirror -R --no-perms --verbose --exclude manifest.json -x '^obraz/' -x '^stahnout/' {dist} .")
        print(f"mirror -R --no-perms --verbose --delete {dist}/stahnout stahnout")
        print(f"put -O . {dist}/manifest.json")
        print("bye")
        return

    beze_zmeny = [u for u, v in nove.items() if zive.get(u) == v]
    nahrat = [u for u in nove if u not in beze_zmeny]
    mb = lambda urls: sum(nove[u][0] for u in urls) / 1e6
    if vse:
        print("Zadáno --vse, nahraju všechno.", file=sys.stderr)
    elif not zive:
        print("Živý manifest na serveru nemám, nahraju všechno.", file=sys.stderr)
    print(f"Části obrazu: {len(nahrat)} se nahraje ({mb(nahrat):.0f} MB), "
          f"{len(beze_zmeny)} beze změny na serveru ({mb(beze_zmeny):.0f} MB).", file=sys.stderr)

    print("set ssl:verify-certificate yes")
    print("set cmd:fail-exit yes")  # při první chybě skončit, ať manifest nejde na server po neúplném nahrání
    # Web a ostatní soubory v kořeni (složky s vlastním mirror jsou níže, manifest úplně nakonec).
    print(f"mirror -R --no-perms --verbose --exclude manifest.json -x '^obraz/' -x '^stahnout/' {dist} .")
    # Změněné části obrazu se nahrají vždy (put přepíše soubor bez ohledu na časy).
    for u in nahrat:
        print(f"put -O obraz {dist}/{u}")
    print(f"mirror -R --no-perms --verbose --delete {dist}/stahnout stahnout")
    print(f"put -O . {dist}/manifest.json")
    # Až server ukazuje na nový manifest: smazat z obraz/ všechno, co v něm není (staré části).
    # Všechny části nového obrazu jsou výjimky, takže se tady nic nepřenáší ani nemaže z nich.
    vyjimky = " ".join(f"-x '{regex(os.path.basename(u))}'" for u in nove)
    print(f"mirror -R --no-perms --verbose --delete {vyjimky} {dist}/obraz obraz")
    print("bye")

main()
