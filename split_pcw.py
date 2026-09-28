#!/usr/bin/env python3
"""Split an Eragon world .pcw into its logical parts.

Reverse-engineered layout (world .pcw, Stormfront "PCWB" format, version 6):

    [+0x0000 .. +0x1000)  fixed header block (see dump_header())
    [+0x1000 .. F        zone metadata directory + geometry blocks
    [F       .. L        contiguous packed DDS texture run
    [L       .. EOF)     trailing 0x1000-alignment padding (mostly NUL)

where F = offset of the first PCIM-referenced 'DDS ' block and
      L = end offset of the last such block.  Textures are described by
      "PCIM" reference descriptors (not inline) inside the geometry area.

A companion sibling file "<name>.wad" (sig "wad\\x00pc\\x00\\x00") holds the
bulk textures (inline 193-byte PCIM containers) + scripts/animations; the
.pcw carries geometry + a small local texture set of its own.
"""
import argparse
import os
import re
import struct

PCIM_FIELDS = struct.Struct("< IIII")   # ver, dds+193, dds_bytes, dds_offset


def read_pcw(path):
    with open(path, "rb") as f:
        return f.read()


def parse_header(data):
    """Return a dict of the DWORD fields in the 0x1000-byte .pcw header."""
    w = struct.unpack_from("<64I", data, 0)
    hdr = {
        "signature": data[0:4],
        "version": w[1],
        "field2": w[2],            # 0x1000 (block alignment)
        "file_size": w[3],         # == len(data)
        "field4": w[4],            # 0x1000
        "region5": w[5],           # partition size A
        "region6": w[6],           # partition size B  (w5 + w6 == file_size)
        "field7": w[7],            # 1
        "field8": w[8],            # 0x08002000 (constant)
        "field9": w[9],            # 1
        "counts_12_15": (w[12], w[13], w[14], w[15]),
        "count_17": w[17],
        "counts_19_20": (w[19], w[20]),
        "count_21": w[21],         # 1 when world present
        "offs_24": w[24],
        "offs_25": w[25],
        "offs_26": w[26],
        "offs_27": w[27],
        "offs_29": w[29],
        "offs_33": w[33],
        "offs_34": w[34],
        "offs_35": w[35],
        "offs_36_38": (w[36], w[37], w[38]),
    }
    return hdr


def find_pcim_textures(data):
    """Return list of (pcim_off, dds_off, dds_bytes)."""
    out = []
    for m in re.finditer(b"PCIM", data):
        p = m.start()
        if p + 20 > len(data):
            continue
        ver, dds_p193, dds_bytes, dds_off = PCIM_FIELDS.unpack_from(data, p + 4)
        if ver == 1 and (dds_p193 == dds_bytes + 193) and data[dds_off:dds_off + 4] == b"DDS ":
            out.append((p, dds_off, dds_bytes))
        elif ver == 1 and data[dds_off:dds_off + 4] == b"DDS ":
            out.append((p, dds_off, dds_bytes))
    out.sort(key=lambda t: t[1])    # order by DDS offset
    return out


def section_map(path):
    data = read_pcw(path)
    n = len(data)
    hdr = parse_header(data)
    tex = find_pcim_textures(data)
    if not tex:
        raise ValueError("no PCIM-referenced textures found")
    first = tex[0][1]
    last_end = max(dds_off + dds_bytes for _, dds_off, dds_bytes in tex)
    seg = {
        "header": (0, 0x1000),
        "meta_geometry": (0x1000, first),
        "textures": (first, last_end),
        "padding": (last_end, n),
    }
    return hdr, tex, seg


def main():
    ap = argparse.ArgumentParser(description="Inspect / split an Eragon world .pcw")
    ap.add_argument("pcw")
    ap.add_argument("--outdir", help="dump textures and parts here")
    args = ap.parse_args()

    data = read_pcw(args.pcw)
    n = len(data)
    hdr, tex, seg = section_map(args.pcw)

    print(f"{args.pcw}  ({n} bytes)")
    print(f"  sig={hdr['signature']} version={hdr['version']} file_size=0x{hdr['file_size']:x} "
          f"(match={hdr['file_size'] == n})")
    print(f"  w5+w6={hdr['region5']:#x}+{hdr['region6']:#x} = "
          f"{hdr['region5'] + hdr['region6']:#x} (== file_size: "
          f"{hdr['region5'] + hdr['region6'] == n})")
    print(f"  counts w12..15={hdr['counts_12_15']}  w17={hdr['count_17']}  "
          f"w19,20={hdr['counts_19_20']}  w21={hdr['count_21']}")
    print(f"  offsets w24={hdr['offs_24']:#x} w25={hdr['offs_25']:#x} "
          f"w26={hdr['offs_26']:#x} w27={hdr['offs_27']:#x} "
          f"w29={hdr['offs_29']:#x} w33={hdr['offs_33']:#x} "
          f"w34={hdr['offs_34']:#x} w35={hdr['offs_35']:#x} "
          f"w36..38={[hex(x) for x in hdr['offs_36_38']]}")

    print("\n  section map:")
    for name, (a, b) in seg.items():
        print(f"    {name:14s} {a:09x} .. {b:09x}  ({b - a:9d} bytes)")

    print(f"\n  {len(tex)} embedded PCIM->DDS textures:")
    for i, (p, doff, dbytes) in enumerate(tex):
        w_, h_ = struct.unpack_from("<II", data, doff + 12)
        # DDS header: height @ +12, width @ +16 ; 4cc @ +84
        fourcc = bytes(data[doff + 84: doff + 88])
        print(f"    [{i:2d}] PCIM@{p:08x} DDS@{doff:08x} {dbytes:8d}B  "
              f"{h_ if False else struct.unpack_from('<I', data, doff + 12)[0]}x"
              f"{struct.unpack_from('<I', data, doff + 16)[0]} fourcc={fourcc}")

    if args.outdir:
        os.makedirs(args.outdir, exist_ok=True)
        base = os.path.splitext(os.path.basename(args.pcw))[0]
        for name, (a, b) in seg.items():
            with open(os.path.join(args.outdir, f"{base}.{name}.bin"), "wb") as f:
                f.write(data[a:b])
        for i, (p, doff, dbytes) in enumerate(tex):
            with open(os.path.join(args.outdir, f"{base}.tex{i:02d}.dds"), "wb") as f:
                f.write(data[doff:doff + dbytes])
        print(f"\n  wrote parts + {len(tex)} texture files to {args.outdir}")


if __name__ == "__main__":
    main()
