#!/usr/bin/env python3
"""Vypíše minimální verzi macOS ze souboru Mach-O (i universal) a hlídá limity.

    minos.py SOUBOR [--max x86_64=10.15] [--max arm64=11.0]

Skončí chybou (kód 1), když některá část vyžaduje novější macOS, než je limit.
Používá se při sestavení Golem Tvůrce: Intel část musí běžet na macOS 10.15 Catalina
(binárky Go 1.23+ a novější vyžadují macOS 11 – viz GO_INTEL_MAC v build.sh).
"""
import struct
import sys

CPU = {0x01000007: "x86_64", 0x0100000C: "arm64"}


def fmt(v):
    return "%d.%d.%d" % (v >> 16, (v >> 8) & 0xFF, v & 0xFF)


def parse_version(text):
    parts = [int(p) for p in text.split(".")] + [0, 0]
    return (parts[0] << 16) | (parts[1] << 8) | parts[2]


def slice_minos(data, off):
    magic = struct.unpack_from("<I", data, off)[0]
    if magic != 0xFEEDFACF:
        raise SystemExit("není 64bitový Mach-O (magic %x)" % magic)
    cputype, _, _, ncmds = struct.unpack_from("<iiII", data, off + 4)
    p = off + 32
    found = None
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", data, p)
        if cmd == 0x32:  # LC_BUILD_VERSION
            found = struct.unpack_from("<I", data, p + 12)[0]
        elif cmd == 0x24 and found is None:  # LC_VERSION_MIN_MACOSX
            found = struct.unpack_from("<I", data, p + 8)[0]
        p += size
    return CPU.get(cputype, hex(cputype)), found


def main(argv):
    if len(argv) < 2:
        raise SystemExit(__doc__)
    path, limits = argv[1], {}
    rest = argv[2:]
    while rest:
        if rest[0] != "--max" or len(rest) < 2 or "=" not in rest[1]:
            raise SystemExit(__doc__)
        arch, ver = rest[1].split("=", 1)
        limits[arch] = parse_version(ver)
        rest = rest[2:]

    data = open(path, "rb").read()
    slices = []
    if struct.unpack_from(">I", data, 0)[0] == 0xCAFEBABE:  # universal
        count = struct.unpack_from(">I", data, 4)[0]
        for i in range(count):
            _, _, off, _, _ = struct.unpack_from(">iiIII", data, 8 + 20 * i)
            slices.append(slice_minos(data, off))
    else:
        slices.append(slice_minos(data, 0))

    bad = False
    for arch, minos in slices:
        shown = fmt(minos) if minos is not None else "neuvedeno"
        verdict = ""
        if arch in limits and minos is not None and minos > limits[arch]:
            verdict = "  <-- NOVĚJŠÍ, než je povoleno (%s)" % fmt(limits[arch])
            bad = True
        print("%s: %s vyžaduje macOS %s%s" % (path.rsplit("/", 1)[-1], arch, shown, verdict))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
