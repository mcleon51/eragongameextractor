# Eragon (2006, PC, Stormfront) — world `.pcw` archive format spec

Research-only reverse engineering of the `.pcw` world archive, based on the
shipping files under
`C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\`.

All integers are **little-endian**.

Tested files: `BrCamp.pcw` (25657344 B), `BrGorge`, `BrRiver`, `CaRazac`,
`CaSpine`, `DaBridge`, `DaDocks`, `DaTown`, `DzFight`, `GaThrone`, `GiCity`,
`GiDurza`, `GiKeep`, `RaChase`, `RaTrap`, `VaBat`, `VaUrg` (all `Size *
0x1000` aligned). Companion sibling `.wad` files were also inspected for the
relationship study.

---

## 0. One-paragraph summary

A `.pcw` file is a self-contained container with signature **`PCWB`** (version
`6`). Its first 0x1000 bytes are a fixed header. The remainder is a
metadata/zone-directory + geometry area followed by a **contiguous pack of DDS
textures** near the end of the file. Each texture is *described* by a small
**`PCIM`** reference descriptor living in the geometry area; the descriptor
points at a `DDS ` block located later in the file. The `.pcw` does **not**
reference the sibling `.wad` by offset, nor embed it: it carries its own small
texture set plus all geometry. The sibling `.wad` (sig `wad\0pc\0\0`) is a
separate content archive holding the bulk of the textures (as inline 193-byte
`PCIM` containers) plus scripts/animation names.

---

## (a) `.pcw` header layout (first 0x1000 bytes)

Header block = `0x0000..0x1000`. Only field words below are live; the rest of
the block (≈0x116..0x1000) is zero padding.

All offset/offset fields are **file offsets** (absolute, not section-relative).

| off | size | name | BrCamp value | meaning / observation |
|----:|----:|------|-------------:|-----------------------|
| 0x00 | 4 | signature | `PCWB` | magic |
| 0x04 | 4 | version | `6` | all files tested = 6 |
| 0x08 | 4 | block | `0x1000` | constant (header block size / alignment) |
| 0x0C | 4 | file_size | `0x1878000` | == actual file byte size (verified) |
| 0x10 | 4 | block2 | `0x1000` | constant |
| 0x14 | 4 | region_a | `0x17000` | partition size A |
| 0x18 | 4 | region_b | `0x1861000` | partition size B |
| 0x1C | 4 | c1 | `1` | constant |
| 0x20 | 4 | c2 | `0x08002000` | constant across all files |
| 0x24 | 4 | c3 | `1` | constant |
| 0x28 | 4 | pad | `0` | |
| 0x2C | 4 | pad | `0` | |
| 0x30 | 4 | q12 | `9` | per-world grid/count field (see table) |
| 0x34 | 4 | q13 | `7` | |
| 0x38 | 4 | q14 | `6` | |
| 0x3C | 4 | q15 | `8` | |
| 0x40 | 4 | pad | `0` | |
| 0x44 | 4 | q17 | `4` | count field |
| 0x48 | 4 | pad | `0` | |
| 0x4C | 4 | q19 | `5` | count field |
| 0x50 | 4 | q20 | `5` | count field |
| 0x54 | 4 | q21 | `1` | world-present flag: 1 for real worlds, 0 for empty/combat maps |
| 0x58–0x5C | 8 | pad | `0` | |
| 0x60 | 4 | off24 | `0x14D0` | file offset → zone-directory table |
| 0x64 | 4 | off25 | `0x15390` | file offset → metadata struct (0 on empty maps) |
| 0x68 | 4 | off26 | `0x15BE0` | file offset |
| 0x6C | 4 | off27 | `0x15CA0` | file offset |
| 0x70 | 4 | pad | `0` | |
| 0x74 | 4 | off29 | `0x15D20` | file offset |
| 0x78 | 4 | pad | `0` | |
| 0x7C | 4 | pad | `0` | |
| 0x80 | 4 | pad | `0` | |
| 0x84 | 4 | off33 | `0x15FE0` | file offset |
| 0x88 | 4 | off34 | `0x15DA0` | file offset |
| 0x8C | 4 | off35 | `0x15FE0` | file offset |
| 0x90 | 4 | s36 | `0x1000` | offset (start of zone entries?) |
| 0x94 | 4 | s37 | `0x1320` | offset |
| 0x98 | 4 | s38 | `0x1398` | offset |
| 0x9C–0xA0 | 8 | pad | `0` | |
| 0xA4 | 12 | vec | 3 floats 0.92,0.99,1.0 | 3D vector (world extent/origin) |
| 0xB0 | 28 | mat | 7 floats | transform/quaternion + … |
| 0xD0 | 4 | m | `14` | = number of embedded textures (here 14) |
| 0xD4–0xDF | 12 | pad | `0` | |
| 0xE0 | 4 | pt | `0xC11E4E` | file offset (~12 MB) |
| 0xE8 | 4 | a | `0x240` | count / value |
| 0xEC | 4 | b | `0x28E0` | count / value |
| 0xF0 | 4 | c | `0x00AFF788` | file offset |
| 0xF4 | 4 | d | `0x10A80` | count |
| 0xF8 | 4 | e | `0x1094DC` | count / value |
| 0xFC | 4 | f | `0x65859` | count / value |
| 0x100 | 4 | g | `0x4C10C` | count / value |
| 0x104 | 4 | h | `0x3FCE` | count |
| 0x108 | 4 | i | `0x6D (=109)` | grid height? / count |
| 0x10C | 4 | j | `0x5F (=95)` | grid width? / count |
| 0x110 | 4 | k | `0x215 (=533)` | count |
| 0x114 | 4 | l | `0x1C1 (=449)` | count |

`region_a + region_b == file_size` for **every** file (verified). They appear to
split the file into two partitions; the first partition wraps header +
zone-directory + geometry, the second wraps the texture pack + padding. Their
exact per-file semantics are not fully pinned down (see §4).

### Per-world varying counts (`q12..q15`, `q17`, `q19`, `q20`)

| file | size | q12,q13,q14,q15 | q17 | q19,q20 | q21 |
|------|-----:|----------------:|----:|--------:|----:|
| BrCamp | 0x1878000 | 9,7,6,8 | 4 | 5,5 | 1 |
| BrGorge | 0x379c000 | 10,8,11,10 | 5 | 12,12 | 1 |
| BrRiver | 0x2da0000 | 9,7,8,8 | 23 | 9,9 | 1 |
| CaRazac | 0x28a2000 | 8,6,6,7 | 1 | 13,11 | 1 |
| CaSpine | 0x2002000 | 7,6,6,6 | 6 | 15,15 | 1 |
| DaBridge | 0x25d0000 | 5,4,4,4 | 2 | 56,25 | 1 |
| DaDocks | 0x3923000 | 8,7,7,7 | 32 | 97,16 | 1 |
| DaTown | 0x3380000 | 8,10,7,7 | 20 | 60,17 | 1 |
| DzFight | 0xc10000 | 1,1,0,0 | 1 | 0,0 | 0 |
| GaThrone | 0x1f2c000 | 1,0,1,1 | 1 | 0,0 | 0 |
| GiCity | 0x3ee9000 | 13,13,13,13 | 11 | 21,21 | 1 |
| GiDurza | 0x21d1000 | 11,9,11,10 | 32 | 53,53 | 1 |
| GiKeep | 0x28c1000 | 6,4,6,6 | 2 | 16,15 | 1 |
| RaChase | 0x2d0f000 | 10,8,10,10 | 4 | 21,11 | 1 |
| RaTrap | 0x134e000 | 1,0,1,1 | 2 | 10,10 | 1 |
| VaBat | 0x22df000 | 11,16,9,9 | 3 | 35,14 | 1 |
| VaUrg | 0x1184000 | 1,0,1,1 | 17 | 6,1 | 1 |

Open-world levels have large q-values; the small combat/dungeon maps
(DzFight, GaThrone, RaTrap, VaUrg) collapse most counts to 0/1.

---

## (b) Section map (BrCamp.pcw)

Resolved by scanning for `PCIM` descriptors and the `DDS ` blocks they point at:

| section | start | end | size (B) | content |
|---------|------:|----:|---------:|---------|
| header | `0x00000`  | `0x01000` | 4096 | fixed header (above) |
| meta+geometry | `0x01000` | `0x2AF090` | 2 810 000 | zone directory, per-zone metadata, **PCIM descriptors**, geometry blocks |
| textures | `0x2AF090` | `0x1877070` | 22 839 264 | contiguous packed `DDS ` texture blocks |
| padding | `0x1877070` | `0x1878000` | 3984 | NUL padding to 0x1000 |

The texture section is the bulk of the file (89% here). Texture start/end
vary per file but always end within one 0x1000 block of EOF.

Per-file texture-region stats (from `split_pcw.py`):

| file | PCIM DDS tex | first DDS | last tex end |
|------|------------:|----------:|-------------:|
| BrCamp | 14 | 0x2af090 | 0x1877070 |
| BrGorge | 32 | 0x49d000 | 0x379b3e8 |
| DzFight | 6 | 0x2000 | 0xc0c080 |
| GaThrone | 24 | 0xc2758 | 0x1f2bee8 |
| VaUrg | 17 | 0xa7000 | 0x11833d8 |

---

## (c) Embedded sub-formats

### PCIM descriptor (reference form — used inside `.pcw`)
20-byte record. Multiple such descriptors are stored in the geometry area,
one per texture; they are *not* inline with the pixel data.

| off | size | name | meaning |
|----:|----:|------|---------|
| 0x00 | 4 | `PCIM` | magic |
| 0x04 | 4 | version | `1` |
| 0x08 | 4 | dds_p193 | `dds_bytes + 193` |
| 0x0C | 4 | dds_bytes | total DDS block byte size (128-byte header + pixels) |
| 0x10 | 4 | dds_offset | **absolute file offset** of the `DDS ` block |

Verified: every `PCIM` at `dds_offset` begins with `DDS `, and `dds_p193 ==
dds_bytes + 193` for all entries.

### DDS blocks (`.pcw` texture payload)
Standard `DDS ` header (128 B) followed immediately by pixel data.

All embedded textures are **uncompressed BGRA8888 (4 bytes/pixel)**:
`dds_bytes = 128 + (width*height*4)`. DDS_PIXELFORMAT flags = `0x41`
(ALPHAPIXELS | FOURCC), fourcc = 0, RGB bit count = 32. mip count = 0.

Example set (BrCamp):
`1x256`(1024B), `128x128`×3(65536B), `128x256`(131072B), `256x256`×3,
`512x512`×3, `512x1024`×2, `1024x1024`(1048576B).

Note: some DDS magic strings occur elsewhere in the file that are *not*
texture starts (false positives in binary/geometry data). The reliable way to
enumerate real textures is via the `PCIM` descriptors.

### PCIM container (inline form — used inside sibling `.wad`)
The `.wad` stores the same texture data but **inline** inside a 193-byte
container; the DDS (128 B header + pixels) starts at container offset `193`:

| off | size | meaning |
|----:|----:|---------|
| 0x00 | 4 | `PCIM` |
| 0x04 | 4 | version = 1 |
| 0x08 | 4 | dds_bytes + 193 |
| 0x0C | 4 | dds_bytes |
| 0x10 | 4 | `193` (container size) |
| 0x14..0xC0 | 159 | padding |
| 0xC1 | — | `DDS ` header + pixels |

This matches the task's "193-byte PCIM container" description for the `.wad`,
and shows the `.pcw` uses an offset-based variant of the same descriptor.

### Zone / area directory (geometry-area metadata)
At/around `0x1480` (BrCamp) begins a list of **named sub-area descriptors**,
each step `0xD0` (208) bytes: `"Camp3"`, `"Camp2"`, `"Camp5"`, `"Camp4"`,
`"Camp7"`, `"Camp1"`, `"Camp6"`, `"Default"`, plus `"PPEcave1"`, `"cave2"`.
Each record begins with a 16-byte name, then a 4x4-ish float transform/
extent, then several count fields and file offsets pointing into the data
area (its own geometry/texture region). The list is reachable from header
`off24` (0x14D0), which is an array of 8 offsets each 0xD0 apart
(`0x1500,0x15D0,0x16A0,...,0x1B80`).

### Geometry vs height data
The geometry area is composed of many blocks alternating DWORD-struct data
and short ASCII tables. It contains no single large smooth float grid — i.e.
**no obvious monolithic heightmap**. Float arrays found are sparse (mostly
zeros with occasional spikes), which is characteristic of per-zone mesh/
portal data rather than a raw heightfield. Terrain elevation likely exists as
per-zone structured blocks (transform + repeated grid runs), not a standalone
grid. This is the least-decoded part of the format.

---

## (d) Relationship between `.pcw` and sibling `.wad`

- `.pcw` embeds its **own** small texture set (BrCamp: 14 BGRA DDS). These
  textures are **not** byte-identical to the `.wad`'s and do **not** use the
  `.wad` data.
- `.pcw` never references the sibling `.wad` by offset and does not embed the
  `.wad` bytes (sizes are unrelated; BrCamp `.pcw` 25.6 MB vs `.wad` 23.3 MB).
- `.wad` (sig `wad\0pc\0\0`, version 1) is a general content archive. It holds
  67 `PCIM` textures (BrCamp) plus scripts / animation names
  (`EragonGetHitForwardSmall`, `EragonAttackXOLightning`, …) and model data.
  Its directory is a table of 8-byte `(offset, id)` records (631 entries for
  BrCamp) starting after a small header.

**Conclusion:** `.pcw` = world geometry + zone directory + a small local
texture set. The bulk of textures, scripts and models live in the sibling
`.wad`. To extract a whole visible world you must read both files; to extract
just the world layout/geometry + its lightmaps, the `.pcw` alone suffices.

---

## (e) Python recipe

`split_pcw.py` (in this directory) implements the split. Usage:

```
python split_pcw.py "C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.pcw"
python split_pcw.py "C:\...\BrCamp.pcw" --outdir out     # write parts + DDS files
```

Core logic:

```python
import re, struct

data = open(pcw, 'rb').read()
hdr = struct.unpack_from('<64I', data, 0)      # header DWORDS

textures = []
for m in re.finditer(b'PCIM', data):
    p = m.start()
    ver, p193, dds_bytes, dds_off = struct.unpack_from('<IIII', data, p+4)
    if data[dds_off:dds_off+4] == b'DDS ':
        textures.append((p, dds_off, dds_bytes))
textures.sort(key=lambda t: t[1])

first = textures[0][1]
last   = max(o + b for _, o, b in textures)

parts = {
    'header':        (0x000000, 0x001000),
    'meta_geometry': (0x001000, first),
    'textures':      (first, last),
    'padding':       (last, len(data)),
}
```

The script also verifies `hdr[3] == len(data)`, `hdr[5] + hdr[6] == len(data)`,
and can dump each texture to its own `.dds` file.

---

## Tested file paths

- `C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.pcw`
- `...\worlds\BrCamp.wad` (companion)
- `...\worlds\BrGorge.pcw`, `...\worlds\GaThrone.pcw`, `...\worlds\DzFight.pcw`,
  `...\worlds\VaUrg.pcw` (structure cross-checks)
- All 17 `*.pcw` headers read for the counts table in §(a)
