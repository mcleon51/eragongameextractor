#!/usr/bin/env python3
"""Phase 3: ANIM track format decode + BRXB internals + NM40 per-bone data"""
import struct, math

WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(WAD, "rb") as f:
    data = f.read()

num_files = struct.unpack_from('<I', data, 0x1C)[0]
rec_ptr = 0x28
recs = []
for i in range(num_files):
    off, idx = struct.unpack_from('<II', data, rec_ptr + i * 8)
    recs.append((idx, off))
recs.sort(key=lambda r: r[1])
lib_recs = {}
for idx, lo in recs:
    tf, sz, off, pad = struct.unpack_from('<IIII', data, lo)
    lib_recs[idx] = (tf, sz, off, pad)

# =========================================================
# 1) ANIM track record format: dump raw bytes of a clip
# =========================================================
print("=" * 70)
print("ANIM TRACK FORMAT: EragonAttackX raw bytes")
print("=" * 70)

# Find EragonAttackX
eragon_aniz = 0x7D000
eragon_size = 0x17D38

pos = eragon_aniz
clip_offs = []
while True:
    i = data.find(b'anim', pos, eragon_aniz + eragon_size)
    if i < 0:
        break
    clip_offs.append(i)
    pos = i + 4

for co in clip_offs:
    name = data[co+0x6C:co+0x6C+48].split(b'\x00')[0].decode('ascii', 'replace')
    if name == 'EragonAttackX':
        hdr = struct.unpack_from('<24I', data, co)
        bsz = hdr[7]
        trk_count = hdr[11]
        trk_off = hdr[12]
        print(f"  Clip 'EragonAttackX' @0x{co:X}")
        print(f"  +0x00=0x{hdr[0]:08X} +0x04={hdr[1]} +0x08={hdr[2]} +0x0C={hdr[3]}")
        print(f"  +0x10={hdr[4]} +0x14={hdr[5]} +0x18={hdr[6]} +0x1C=0x{hdr[7]:X} ({hdr[7]})")
        print(f"  +0x20={hdr[8]} +0x24={hdr[9]} +0x28={hdr[10]}")
        print(f"  +0x2C={hdr[11]} (track_count?) +0x30=0x{hdr[12]:X} (track_off?)")
        print(f"  +0x34={hdr[13]} +0x38={hdr[14]} +0x3C={hdr[15]}")
        print(f"  +0x40={hdr[16]} +0x44={hdr[17]} +0x48={hdr[18]} +0x4C={hdr[19]}")
        print(f"  +0x50={hdr[20]} +0x54={hdr[21]} +0x58={hdr[22]} +0x5C={hdr[23]}")
        
        # Dump full header as u32 values
        print(f"\n  Full header (24 u32 = 96 bytes):")
        for i in range(24):
            v = hdr[i]
            # Also interpret as u16 pair
            lo = v & 0xFFFF
            hi = (v >> 16) & 0xFFFF
            f = struct.unpack_from('<f', data, co + i*4)[0]
            print(f"    +0x{i*4:02X}: 0x{v:08X} ({v:12d}) u16=({lo:5d},{hi:5d}) float={f:.6f}")
        
        # Dump bytes from +0x60 to end of clip
        print(f"\n  Bytes from +0x60 to +0x{bsz:X}:")
        remaining = data[co+0x60:co+bsz]
        # Dump as 16-byte lines
        for i in range(0, min(len(remaining), 0x120), 16):
            chunk = remaining[i:i+16]
            hex_str = ' '.join(f'{b:02X}' for b in chunk)
            # Also try u16 interpretation
            u16s = [struct.unpack_from('<H', remaining, i+j*2)[0] for j in range(8) if i+j*2+2 <= len(remaining)]
            u16_str = ' '.join(f'{u:5d}' for u in u16s)
            # Float interpretation
            f32s = []
            for j in range(4):
                if i+j*4+4 <= len(remaining):
                    f32s.append(struct.unpack_from('<f', remaining, i+j*4)[0])
            f32_str = ' '.join(f'{f:10.4f}' for f in f32s if -1000 < f < 1000)
            print(f"    +0x{0x60+i:04X}: {hex_str}")
            print(f"           u16: {u16_str}")
            print(f"           f32: {f32_str}")
        break

# =========================================================
# 2) Let's also look at EragonIdleNeutral (simple idle)
# =========================================================
print("\n" + "=" * 70)
print("ANIM TRACK FORMAT: EragonIdleNeutral raw bytes")
print("=" * 70)

for co in clip_offs:
    name = data[co+0x6C:co+0x6C+48].split(b'\x00')[0].decode('ascii', 'replace')
    if name == 'EragonIdleNeutral':
        hdr = struct.unpack_from('<24I', data, co)
        bsz = hdr[7]
        trk_count = hdr[11]
        trk_off = hdr[12]
        print(f"  Clip 'EragonIdleNeutral' @0x{co:X}")
        print(f"  bsz=0x{bsz:X} ({bsz}) track_count={trk_count} track_off=0x{trk_off:X}")
        
        # Dump header
        print(f"\n  Header:")
        for i in range(24):
            v = hdr[i]
            f = struct.unpack_from('<f', data, co + i*4)[0]
            print(f"    +0x{i*4:02X}: 0x{v:08X} ({v:12d}) float={f:.6f}")
        
        # Dump bytes from +0x60 to +0x120
        print(f"\n  Bytes from +0x60:")
        remaining = data[co+0x60:co+bsz]
        for i in range(0, min(len(remaining), 0x140), 16):
            chunk = remaining[i:i+16]
            hex_str = ' '.join(f'{b:02X}' for b in chunk)
            u16s = [struct.unpack_from('<H', remaining, i+j*2)[0] for j in range(8) if i+j*2+2 <= len(remaining)]
            u16_str = ' '.join(f'{u:5d}' for u in u16s)
            print(f"    +0x{0x60+i:04X}: {hex_str}")
            print(f"           u16: {u16_str}")
        break

# =========================================================
# 3) NM40: try to find the data that ANIM values point to
#    EragonAttackX track values: 121, 128, 226, 227, 230, 224
#    EragonWalkSword value=232, EragonReadySword size=232
# =========================================================
print("\n" + "=" * 70)
print("NM40: CHECK WHAT'S AT SMALL OFFSET VALUES")
print("=" * 70)

nm40 = 0x5000
# Check the values found in tracks
for val in [0, 3, 121, 128, 226, 227, 230, 224, 232]:
    abs_off = nm40 + 0x3000 + val * 4  # or maybe val * 8?
    if abs_off + 32 <= len(data):
        raw = data[abs_off:abs_off+32]
        vals_u32 = struct.unpack_from('<8I', raw)
        vals_u16 = struct.unpack_from('<16H', raw)
        vals_f = struct.unpack_from('<8f', raw)
        print(f"\n  val={val} -> NM40+0x{0x3000+val*4:05X}:")
        print(f"    u32: {[f'0x{v:08X}' for v in vals_u32[:8]]}")
        print(f"    u16: {list(vals_u16[:16])}")
        print(f"    f32: {[round(f,4) for f in vals_f[:8]]}")

# =========================================================
# 4) BRXB: dump full internal structure of largest one
# =========================================================
print("\n" + "=" * 70)
print("BRXB DEEP DUMP: largest block @0x153D390")
print("=" * 70)

brxb_off = 0x153D390
brxb_sz = 0x380C
hdr = struct.unpack_from('<4I', data, brxb_off)
print(f"  Header: {hdr}")
nsub = hdr[1]
total = hdr[2]
hdr_size = hdr[3]
print(f"  nsub={nsub} total_size=0x{total:X} hdr_size=0x{hdr_size:X}")

# Dump full header (0x30 bytes)
print(f"\n  Full header (0x30 bytes):")
for i in range(0x30 // 4):
    v = struct.unpack_from('<I', data, brxb_off + i*4)[0]
    f = struct.unpack_from('<f', data, brxb_off + i*4)[0]
    f_ok = -1000 < f < 1000 and not math.isnan(f) and f != 0
    tag = f" f={f:.4f}" if f_ok else ""
    print(f"    +0x{i*4:02X}: 0x{v:08X} ({v:10d}){tag}")

# Dump 12 sub-blocks - each should start at hdr_size + i * (total-hdr_size)/12
# Actually, look for patterns
print(f"\n  Raw bytes from +0x{hdr_size:X} to +0x{hdr_size+0xC0:X}:")
for i in range(0, 0xC0, 16):
    off = brxb_off + hdr_size + i
    chunk = data[off:off+16]
    u16s = struct.unpack_from('<8H', chunk)
    f4 = struct.unpack_from('<4f', chunk)
    print(f"    +0x{hdr_size+i:04X}: u16={list(u16s)} f={[round(x,4) for x in f4]}")

# Look for sub-block headers (u32 size fields?)
print(f"\n  Looking for sub-block boundaries...")
pos = hdr_size
for s in range(nsub):
    if pos + 8 > brxb_sz:
        break
    v0 = struct.unpack_from('<I', data, brxb_off + pos)[0]
    v1 = struct.unpack_from('<I', data, brxb_off + pos + 4)[0]
    f0 = struct.unpack_from('<f', data, brxb_off + pos)[0]
    f1 = struct.unpack_from('<f', data, brxb_off + pos + 4)[0]
    print(f"    sub[{s}] @+0x{pos:04X}: 0x{v0:08X} 0x{v1:08X} f=({f0:.4f},{f1:.4f})")
    # Show first 4 u32s
    vals = struct.unpack_from('<4I', data, brxb_off + pos)
    fvals = struct.unpack_from('<4f', data, brxb_off + pos)
    print(f"           vals={[f'0x{v:08X}' for v in vals]} f={[round(f,4) for f in fvals]}")
    
    # Heuristic: if v0 or v1 looks like a size...
    if 20 < v0 < 10000:
        pos += v0
    elif 20 < v1 < 10000:
        pos += v1
    else:
        # Just advance by a fixed amount
        pos += (brxb_sz - hdr_size) // nsub

# =========================================================
# 5) BRXB: just dump first 0x200 bytes as mixed u16/f32
# =========================================================
print("\n" + "=" * 70)
print("BRXB @0x153D390: dump +0x30 to +0x230 as f32 sequences")
print("=" * 70)

for off in range(brxb_off + 0x30, brxb_off + 0x230, 4):
    v = struct.unpack_from('<f', data, off)[0]
    rel = off - brxb_off
    if -50 < v < 50 and v != 0 and not math.isnan(v):
        print(f"    +0x{rel:04X}: {v:10.4f}")
    elif v == 0:
        print(f"    +0x{rel:04X}: {v:10.4f} (zero)")
    else:
        u = struct.unpack_from('<I', data, off)[0]
        print(f"    +0x{rel:04X}: 0x{u:08X} ({u})")

# =========================================================
# 6) Try different BRXB sub-block interpretations
# =========================================================
print("\n" + "=" * 70)
print("BRXB: assume 7-float sub-blocks (pos+quat)")
print("=" * 70)

for stride_f in [7, 8, 10, 12, 14, 16]:
    stride_b = stride_f * 4
    n_possible = (brxb_sz - hdr_size) // stride_b
    if n_possible == nsub:
        print(f"\n  stride={stride_f} floats ({stride_b} bytes) -> {n_possible} blocks == {nsub} sub-blocks!")
        for i in range(min(nsub, 6)):
            off = brxb_off + hdr_size + i * stride_b
            vals = struct.unpack_from(f'<{stride_f}f', data, off)
            print(f"    [{i}] {[round(v,4) for v in vals]}")

# =========================================================
# 7) NM40: scan for per-bone track structures
#    Look for runs of u16 values that match bone indices
# =========================================================
print("\n" + "=" * 70)
print("NM40: PER-BONE TRACK STRUCTURE SCAN")
print("=" * 70)

# The NM40 +0x11C has 26 bone indices.
# Between +0x11C and the data at +0x3000, there's 0x2EE4 = 12004 bytes.
# With 26 bones: 12004 / 26 = 461 bytes per bone
# With 86 bones: 12004 / 86 = 139 bytes per bone

# Let's look at the region from +0x138 to +0x3000 as a table
# The byte sequence at +0x11C ends at +0x138
# Then there's a region from +0x138 to +0x3000

# Check if the region from +0x138 to +0x3000 contains a lookup table
# with entries for each of the 86 bones
print("  NM40+0x138 to +0x3000 (0x2EC8 bytes)")
table_start = nm40 + 0x138
table_size = 0x3000 - 0x138

# If each bone has an entry: 0x2EC8 / 86 = 0x58 = 88 bytes per bone
entry_size = table_size // 86
print(f"  If 86 entries: {table_size} / 86 = {entry_size} bytes per bone")

# If 86 entries of u32: 86 * 4 = 344 bytes... too small
# If 86 entries of u16: 86 * 2 = 172 bytes... too small
# If 86 entries of 88 bytes: 86 * 88 = 7568 bytes, table_size = 11976... doesn't match

# Try different entry sizes
for es in [2, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 52, 56, 60, 64, 88, 112, 128, 136, 140]:
    n = table_size // es
    if 80 <= n <= 90:
        print(f"  Entry size {es}: {n} entries (close to 86)")

# =========================================================
# 8) NM40: what if the table maps bone index to data offset?
# =========================================================
print("\n" + "=" * 70)
print("NM40: BONE-TO-DATA MAPPING TABLE")
print("=" * 70)

# Check if there's a simple mapping: for each bone, a u32 offset into the +0x3000 region
# Try reading as 86 u32 entries starting at +0x138
print("  Trying 86 x u32 entries at +0x138:")
offsets = []
for i in range(86):
    v = struct.unpack_from('<I', data, nm40 + 0x138 + i*4)[0]
    offsets.append(v)
print(f"  First 20: {[f'0x{v:X}' for v in offsets[:20]]}")
print(f"  Max: 0x{max(offsets):X} ({max(offsets)})")
print(f"  Non-zero count: {sum(1 for v in offsets if v > 0)}")

# Check if the non-zero ones point into NM40 data region
print("  Non-zero offsets:")
for i, v in enumerate(offsets):
    if v > 0:
        print(f"    bone {i:3d}: 0x{v:08X} ({v:8d})")

# Try as 86 x (u16,u16) pairs
print("\n  Trying 86 x (u16,u16) pairs at +0x138:")
for i in range(20):
    a, b = struct.unpack_from('<HH', data, nm40 + 0x138 + i*4)
    print(f"    [{i}] ({a:5d}, {b:5d})")

# =========================================================
# 9) Let's look at adat structure (460 of them!)
# =========================================================
print("\n" + "=" * 70)
print("ADAT STRUCTURE (sample)")
print("=" * 70)

adat_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'adat':
        adat_recs.append((off, sz, idx))

# Dump first 3 adat blocks
for off, sz, idx in adat_recs[:3]:
    print(f"\n  adat @0x{off:X} size=0x{sz:X} ({sz} bytes):")
    hdr = struct.unpack_from('<16I', data, off)
    for i in range(16):
        v = hdr[i]
        f = struct.unpack_from('<f', data, off + i*4)[0]
        in_r = -100 < f < 100 and not math.isnan(f) and f != 0
        tag = f" f={f:.4f}" if in_r else ""
        print(f"    +0x{i*4:02X}: 0x{v:08X} ({v:10d}){tag}")

# =========================================================
# 10) Check the arpc block (640KB!)
# =========================================================
print("\n" + "=" * 70)
print("ARPC BLOCK @0xE2F000")
print("=" * 70)

arpc_off = 0xE2F000
arpc_sz = 0x9C000
hdr = struct.unpack_from('<16I', data, arpc_off)
for i in range(16):
    v = hdr[i]
    f = struct.unpack_from('<f', data, arpc_off + i*4)[0]
    in_r = -1000 < f < 1000 and not math.isnan(f) and f != 0
    tag = f" f={f:.4f}" if in_r else ""
    print(f"  +0x{i*4:02X}: 0x{v:08X} ({v:10d}){tag}")

# Check for magic within arpc
for m in [b'anim', b'adat', b'hier', b'NM40', b'brxb', b'BSH\x00']:
    idx_m = data.find(m, arpc_off, arpc_off + arpc_sz)
    if idx_m >= 0:
        print(f"  Found {m!r} at +0x{idx_m - arpc_off:05X}")

# Check for sub-blocks
print("\n  First 256 bytes as u32:")
for i in range(64):
    v = struct.unpack_from('<I', data, arpc_off + i*4)[0]
    f = struct.unpack_from('<f', data, arpc_off + i*4)[0]
    in_r = -1000 < f < 1000 and not math.isnan(f) and f != 0
    tag = f" f={f:.4f}" if in_r else ""
    if v != 0 or in_r:
        print(f"    +0x{i*4:04X}: 0x{v:08X} ({v:10d}){tag}")
