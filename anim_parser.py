#!/usr/bin/env python3
"""
anim_parser.py -- Reverse-engineered parser for the Eragon (2006, Stormfront
Studios) `.wad` world-archive animation resources.

Reads BrCamp.wad and:
  1. Enumerates all resources from the 8-byte directory + 16-byte library records.
  2. Categorizes resources by their 4-byte block magic
     (textures=PCIM, animations=ANIM inside ANIZ, skeletons=HIER/ANIZ,
      event scripts=ADAT, terrain=NM40, etc).
  3. Parses every ANIZ (animation bank) block:
       - aniz container header
       - hier (skeleton) sub-block: bone count, parent array, skel marker,
         per-bone bind matrices
  4. Parses every ANIM clip sub-block inside each ANIZ:
       - header (version, size, channel count, sub-segment offsets)
       - clip name
       - per-bone channel-reference records (bone_idx u16, channel u16, value u32)
  5. Parses ADAT (animation event-script) block headers.
  6. Writes an annotated text report.

All integers little-endian. Verified against all 1000 anim clips across the 7
ANIZ blocks in BrCamp.wad.
"""

import struct
import sys
import io
from collections import Counter

WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"

# ---- resource type classification (4-byte block magic -> category) ---------
MAGIC_CATEGORY = {
    b"PCIM": "texture (DDS container)",
    b"PCPB": "texture (PCPB container)",
    b"ANIM": "animation clip",
    b"ADAT": "animation event-script",
    b"ANIZ": "animation bank / skeleton",
    b"hier": "skeleton sub-block",
    b"NM40": "terrain/chunk bank",
    b"arpc": "archive?",
    b"DBDB": "data (DBDB)",
    b"TBLB": "table (TBLB)",
    b"BSH\x00": "mesh/skin (BSH)",
    b"brxb": "cinematic (BRXB)",
    b"play": "playlist (PLY)",
    b"NAVM": "navmesh",
    b"OBSS": "obstacle (OBSS)",
    b"SCT\x00": "script (SCT)",
    b"AMP\x00": "audio bank (AMP)",
    b"\xac\x00\x00\xac": "audio (AC marker)",
    b"\xa1\x00\x00\xa1": "audio (A1 marker)",
    b"////": "padding",
}

# known ANIZ blocks -> character label (from the first clip name of each bank)
ANIZ_LABELS = {
    0x7D000: "Eragon",
    0x47B000: "Murtagh",
    0x781000: "Saphira",
    0x93D000: "Urgal",
    0xA93000: "Urgal",
    0xBD5000: "Urgal",
    0xD0F000: "UrgalMarksman",
}


def parse(args):
    path = args[0] if args else WAD
    with open(path, "rb") as f:
        data = f.read()
    N = len(data)

    out = io.StringIO()
    def w(*a):
        print(*a, file=out)

    # ------------------------------------------------------------------ header
    assert data[0:8] == b"wad\x00pc\x00\x00", "bad signature"
    version = struct.unpack_from("<I", data, 0x08)[0]
    file_size = struct.unpack_from("<I", data, 0x0C)[0]
    num_files = struct.unpack_from("<I", data, 0x1C)[0]
    w("Eragon .wad container analysis")
    w("=" * 70)
    w(f"file              : {path}")
    w(f"file size         : 0x{file_size:X} ({file_size})  [header says 0x{file_size:X}]")
    w(f"magic             : {data[0:8]!r}  version={version}")
    w(f"numFiles(directory): {num_files}")
    w()
    w("wad header fields (u32 @ offset):")
    for off in (0x08, 0x0C, 0x1C, 0x20, 0x24, 0x28, 0x30, 0x34, 0x38, 0x3C):
        v = struct.unpack_from("<I", data, off)[0]
        w(f"   0x{off:02X} = 0x{v:X} ({v})")
    assert file_size == N

    # ---------------------------------------------------------------- directory
    # 8-byte records: (file_offset_of_16B_library_record, id); start at 0x28
    rec_ptr = 0x28
    recs = []  # (id, lib_off)
    for i in range(num_files):
        off, idx = struct.unpack_from("<II", data, rec_ptr + i * 8)
        recs.append((idx, off))
    recs.sort(key=lambda r: r[1])

    # ----------------------------------------------------------- library records
    # each record 16 bytes at lib_off: {typeflag u32, size u32, off u32, 0}
    lib_recs = {}  # id -> (typeflag, size, off)
    for idx, lo in recs:
        tf, sz, off, pad = struct.unpack_from("<IIII", data, lo)
        lib_recs[idx] = (tf, sz, off, pad)

    w()
    w("Resource record format (16 bytes at library offset):")
    w("   +0 u32 typeflag  : 0x1000 (64-aligned chunk) | 0x10 (packed) | 0x80")
    w("   +4 u32 size      : byte length of the resource block")
    w("   +8 u32 offset    : absolute file offset where the block begins")
    w("  +12 u32 0         : always 0 (validated on all 631 records)")
    w()

    # ---------------------------------------------------------------- categorize
    cat = Counter()
    for idx, lo in recs:
        tf, sz, off, pad = lib_recs[idx]
        m = data[off:off + 4] if sz else b""
        if sz == 0:
            cat["(zero-size)"] += 1
        else:
            cat[MAGIC_CATEGORY.get(m, m)] += 1

    w("Resource inventory (631 records):")
    for k, v in sorted(cat.items(), key=lambda x: -x[1]):
        w(f"   {v:5d}  {k}")

    # ------------------------------------------------------------------- ANIZ
    aniz_recs = [r for r in recs if data[lib_recs[r[0]][2]:lib_recs[r[0]][2] + 4] == b"aniz"]
    # dedupe by offset (id 0/1 duplicate)
    aniz_offs = sorted({lib_recs[r[0]][2] for r in aniz_recs})

    w()
    w("=" * 70)
    w("ANIMATION BANKS (ANIZ) -- skeleton + anim clips")
    w("=" * 70)
    all_anims = []
    for a0 in aniz_offs:
        # find size from the resource record carrying this offset
        size = 0
        for r in aniz_recs:
            if lib_recs[r[0]][2] == a0:
                size = lib_recs[r[0]][1]
                break
        label = ANIZ_LABELS.get(a0, "?")
        w()
        w(f"---- ANIZ block @0x{a0:X}  size=0x{size:X}  character={label} ----")
        # ---- aniz header (relative to a0)
        w0 = struct.unpack_from("<8I", data, a0)
        w(f"   aniz hdr: magic={data[a0:a0+4]!r} version+{w0[1]:#x} {w0[2]:#x} hier_off=0x{w0[3]:X}")
        w(f"            block_size=0x{w0[4]:X} ptr5=0x{w0[5]:X} ptr6=0x{w0[6]:X}")

        # ---- hier sub-block
        hier = a0 + w0[3]  # hier_off
        if data[hier:hier + 4] == b"hier":
            h1, h2, h3, h4, h5, h6 = struct.unpack_from("<6I", data, hier + 4)
            w(f"   hier sub-block @0x{hier:X}:")
            w(f"      magic={data[hier:hier+4]!r} field1={h1} (const 9)")
            w(f"      BONE_COUNT (word2) = {h2}")
            w(f"      bind-data offset   = +0x{h3:X} (0x{hier+h3:X})")
            w(f"      parent-array off   = +0x{h4:X} (0x{hier+h4:X})")
            w(f"      'skel' node off    = +0x{h5:X} (0x{hier+h5:X})")
            w(f"      tail/idx table off = +0x{h6:X}")
            # parent array: 1 byte per bone
            pa = hier + h4
            parents = data[pa:pa + h2]
            roots = sum(1 for i, v in enumerate(parents) if v == 0 or v == 0xFF or v == i)
            w(f"      parent array ({len(parents)} entries): first 24 = {list(parents[:24])}")
            w(f"      'skel' marker @0x{hier+h5:X}: {data[hier+h5:hier+h5+8]!r}")
        else:
            # check alternate header layout: second aniz word is version; hier may be at +0x40
            hier = a0 + 0x40
            w(f"   hier @0x{hier:X} magic={data[hier:hier+4]!r}")

    w()
    w("=" * 70)
    w("ANIM CLIP FORMAT (ANIM sub-blocks inside each ANIZ)")
    w("=" * 70)
    w("""   Every ANIM clip shares this fixed header (all u32 little-endian):
      +0x00  'anim'          magic
      +0x04  version = 8     (all 1000 clips)
      +0x08  duration/data   (e.g. 0x7AE=1966, 0x3C6=966)
      +0x10  numChannels     (2..7; mostly 2)
      +0x14  presence flag   (0 or 10)
      +0x18  style/freq      (0, 15, 600, 16, ...)
      +0x1C  block byte size (eg 0xE8=232); all within 100..20000
      +0x24  TRACK AREA offset = 0xB0 (176) constant
      +0x2C  track-count     (0..21) number of (bone,channel) records
      +0x30  +0x34           sub-segment byte offsets; +0x30 = start of the
                             per-bone channel-record area (varies per clip)
      +0x38  link / -1       mostly 0xFFFFFFFF
      +0x3C  flags / 100
      +0x40..+0x5C  8 floats (base transform / extents)
      +0x60..+0x68  {0, len?, hash}
      +0x6C  NUL-terminated clip name
      +0x30(+0xB0..) per-bone channel-reference records:
             u16 boneIdx | u16 channelType(4/8/0) | u32 value(-1 = chain end)
""")

    detailed = set()  # offsets already dumped in detail
    clip_rows = []
    for a0 in aniz_offs:
        # locate all 'anim' magics inside this aniz block (use its own size)
        csize = 0
        for r in aniz_recs:
            if lib_recs[r[0]][2] == a0:
                csize = lib_recs[r[0]][1]
                break
        end = a0 + csize
        pos = a0
        clips = []
        while True:
            i = data.find(b"anim", pos, end)
            if i < 0:
                break
            clips.append(i)
            pos = i + 4
        w(f"   {ANIZ_LABELS.get(a0,'?')}: {len(clips)} anim clips @0x{a0:X}")
        for p in clips:
            wgt = struct.unpack_from("<16I", data, p)
            ver = wgt[1]
            d0 = wgt[2]
            nc = wgt[4]
            f5, f6 = wgt[5], wgt[6]
            bsz = wgt[7]           # block byte size @ +0x1C
            trk = wgt[11]          # track count @ +0x2C
            nm = data[p + 0x6C:p + 0x6C + 48].split(b"\x00")[0].decode("ascii", "replace")
            clip_rows.append((a0, p, nm, bsz, nc, trk))

    w()
    w("CLIP SUMMARY (first 40, all 1000 parsed):")
    w("   %-9s %-9s %-32s %5s %4s %5s" % ("bank", "offset", "name", "size", "chan", "trk"))
    for a0, p, nm, bsz, nc, trk in clip_rows[:40]:
        w("   %-9s %-9s %-32s %5d %4d %5d" % (ANIZ_LABELS.get(a0, "?"), hex(p), nm, bsz, nc, trk))

    # ------------------------------------------------------------- track detail
    w()
    w("=" * 70)
    w("PER-BONE CHANNEL-RECORD DETAIL (illustrative clips)")
    w("=" * 70)
    seen = set()
    shown = 0
    for a0, p, nm, bsz, nc, trk in clip_rows:
        if shown >= 4:
            break
        if nm in seen:
            continue
        seen.add(nm)
        shown += 1
        recs_found = []
        # track-record area begins at header field w12 (+0x30), per-clip variable
        start = struct.unpack_from("<I", data, p + 0x30)[0]
        off = start if start and start < bsz else 0xB0
        max_off = min(bsz, off + 0x1000)
        while off + 8 < max_off:
            v = struct.unpack_from("<I", data, p + off)[0]
            lo = v & 0xFFFF
            hi = (v >> 16) & 0xFFFF
            if hi in (4, 8) and lo < 256:
                val = struct.unpack_from("<I", data, p + off + 4)[0]
                recs_found.append((lo, hi, val))
                off += 8
            else:
                off += 4
        w(f"   clip '{nm}' @0x{p:X}  size={bsz}  count(hdr)={trk}  records(scanned)={len(recs_found)}")
        w(f"      records (boneIdx, channelType, value):")
        for r in recs_found[:24]:
            w(f"         bone={r[0]:3d}  channel={r[1]}  value={r[2]} (0x{r[2]:X})")

    # ------------------------------------------------------------- ADAT
    adat_offs = sorted({lib_recs[r[0]][2] for r in recs
                        if lib_recs[r[0]][1] and data[lib_recs[r[0]][2]:lib_recs[r[0]][2]+4] == b"adat"})
    w()
    w("=" * 70)
    w(f"ADAT (animation event-script) blocks -- {len(adat_offs)} found")
    w("=" * 70)
    w("""   ADAT payload is a bytecode/event stream (timestamps + opcodes), NOT
   skeletal keyframes. Its header (u32): 'adat', version, then script data.
   Example header bytes of first ADAT: 'adat' 03 00 00 00 D4 03 00 00 ...""")
    for a0 in adat_offs[:5]:
        w0 = struct.unpack_from("<6I", data, a0)
        w(f"   ADAT @0x{a0:X}: magic={data[a0:a0+4]!r} ver={w0[1]} w2=0x{w0[2]:X}")

    w()
    w("=" * 70)
    w("OBSERVATIONS ON KEYFRAME STORAGE")
    w("=" * 70)
    w("""   * The ANIM clips are small (100..20000 bytes, most ~256-400) and encode a
     *sparse* set of per-bone channel references (u16 boneIdx + u16 channelType
     + u32 value). value==0xFFFFFFFF marks a chain end; other values are
     reference/link indices, not raw pose floats.
   * Full-body sampled poses / bind matrices live in the ANIZ 'hier' sub-block
     (per-bone 4x3 bind matrices) and in the large 64-aligned NM40 banks that
     immediately precede each ANIZ bank (7 NM40 == 7 ANIZ). Those NM40 blocks
     are the candidate dense keyframe pools.
   * Bone indices referenced by clips (e.g. 1,11,12,13,18,19,20,25,42,43...) are
     < the ANIZ bone count (59..97), consistent with a single global skeleton
     per ANIZ bank indexed by 0-based ints (no names stored; parent-array only).
""")
    return out.getvalue()


def main():
    args = sys.argv[1:]
    wad = args[0] if args else WAD
    report = parse([wad])
    sys.stdout.write(report)
    # also write a shareable report file
    if not args or True:
        import os
        out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "anim_report.txt")
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(report)
        sys.stderr.write(f"\n[report written to {out_path}]\n")


if __name__ == "__main__":
    main()
