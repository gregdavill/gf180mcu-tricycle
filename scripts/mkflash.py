#!/usr/bin/env python3
"""Build a boot flash image for the boot ROM (fw/boot/boot.S).

Usage:
    mkflash.py -o flash.bin [--run MASK] [--at OFFSET=FILE]
               CORE=IMAGE.bin | CORE@ENTRY[=IMAGE.bin] ...

CORE=IMAGE.bin loads IMAGE.bin at address 0 of core CORE's SRAM and
starts the core there. CORE@ENTRY starts core CORE at ENTRY instead (e.g.
0x8000_0400: code in flash, placed with --at), with or without an image
to load. --run is the run mask: the cores the ROM starts (default: every
core given a record; bit 0 makes core 0 jump to its entry); the others
park in the ROM. --at places FILE at flash offset OFFSET (after the boot
records). Words are little endian, as the ROM reads them with word loads
from the flash memory window.
"""

import argparse
import struct
import sys
from pathlib import Path

MAGIC = 0x54434230
SRAM_BYTES = 0x170


def build(images, run=None, blobs=None):
    """images: list of (core, bytes) or (core, bytes, entry); entry None:
    the image at 0. blobs: {offset: bytes} placed at flash offsets past
    the records (0xFF between). Returns the flash image bytes."""
    padded = []
    for core, data, *rest in images:
        entry = rest[0] if rest else None
        data = bytes(data or b"") + bytes((-len(data or b"")) % 4)
        if len(data) > SRAM_BYTES:
            raise ValueError(f"core {core}: {len(data)} bytes, at most {SRAM_BYTES} fit below the registers")
        padded.append((core, data, entry))
    if run is None:
        run = sum(1 << c for c, _, _ in padded)

    def word(w):
        return struct.pack("<I", w & 0xFFFFFFFF)

    out = word(MAGIC) + word(len(padded)) + word(run)
    for core, data, entry in padded:
        if entry is None:
            out += word((core << 24) | len(data)) + data
        else:
            out += word((core << 24) | (1 << 23) | len(data)) + word(entry) + data
    for off, data in sorted((blobs or {}).items()):
        if off < len(out):
            raise ValueError(f"blob at 0x{off:x} overlaps the flash contents (0x{len(out):x} bytes)")
        out += b"\xff" * (off - len(out)) + bytes(data)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--run", type=lambda v: int(v, 0))
    ap.add_argument("--at", action="append", default=[], metavar="OFFSET=FILE")
    ap.add_argument("images", nargs="+", metavar="CORE=IMAGE.bin")
    args = ap.parse_args()

    images = []
    for spec in args.images:
        core, _, path = spec.partition("=")
        core, _, entry = core.partition("@")
        images.append((int(core), Path(path).read_bytes() if path else b"",
                       int(entry, 0) if entry else None))
    try:
        blobs = {int(o, 0): Path(f).read_bytes() for o, f in (a.split("=", 1) for a in args.at)}
        out = build(images, args.run, blobs)
    except ValueError as e:
        sys.exit(str(e))
    Path(args.output).write_bytes(out)
    print(f"{args.output}: {len(out)} bytes, {len(images)} images")


if __name__ == "__main__":
    main()
