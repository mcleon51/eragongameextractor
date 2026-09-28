#!/usr/bin/env python3
"""Phase 2 exploration: BRXB, BSH targets, NM40 keyframe search"""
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
# 1) BRXB blocks
# =========================================================
print("=" * 70)
print("BRXB BLOCK DEEP ANALYSIS")
print("=" * 70)

brxb_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] in (b'brxb', b'BRXB'):
        brxb_recs.append((off, sz, idx))

for off, sz, idx in brxb_recs:
    print(f"\n  BRXB @0x{off:X} size=0x{sz:X} ({sz} bytes)")
    hdr = struct.unpack_from('<4I', data, off)
    nsub = hdr[1]
    total = hdr[2]
    hdr_size = hdr[3]
    print(f"    +0x04={nsub} +0x08=0x{total:X} +0x0C=0x{hdr_size:X}")

    # Dump bytes after header
    for i in range(16):
        pos = 0x10 + i * 4
        if pos + 4 > sz:
            break
        v = struct.unpack_from('<I', data, off + pos)[0]
        f = struct.unpack_from('<f', data, off + pos)[0]
        in_r = -100 < f < 100 and f != 0 and not math.isnan(f)
        tag = f" float={f:.4f}" if in_r else ""
        print(f"    +0x{pos:02X} = 0x{v:08X} ({v}){tag}")

    # Try to find sub-blocks after the header
    pos = hdr_size
    sub_count = 0
    while pos + 8 <= sz and sub_count < 15:
        magic = data[off+pos:off+pos+4]
        sub_sz = struct.unpack_from('<I', data, off+pos+4)[0]
        if sub_sz == 0 or sub_sz > sz:
            break
        print(f"    sub @+0x{pos:04X}: magic={magic!r} size=0x{sub_sz:X} ({sub_sz})")
        # Dump some data
        if pos + 8 + 32 <= sz:
            vals = struct.unpack_from('<8f', data, off+pos+8)
            in_r = all(-100 < v < 100 and not math.isnan(v) for v in vals)
            if in_r:
                print(f"      floats: {[round(v,4) for v in vals]}")
        pos += sub_sz
        sub_count += 1

# =========================================================
# 2) NM40 +0xB8 table structure
# =========================================================
print("\n" + "=" * 70)
print("NM40 @0x5000 +0xB8 TABLE")
print("=" * 70)

nm40 = 0x5000

# The +0x11C region contains what looks like bone indices
# Let's decode it more carefully
print("  +0x11C byte sequence (bone indices?):")
bone_indices = []
for i in range(40):
    b = data[nm40 + 0x11C + i]
    bone_indices.append(b)
print(f"    {bone_indices}")

# Then after that, there are u32 values
print("\n  +0x138 region:")
for i in range(16):
    v = struct.unpack_from('<I', data, nm40 + 0x138 + i*4)[0]
    print(f"    +0x{0x138+i*4:03X}: 0x{v:08X} ({v})")

# =========================================================
# 3) NM40: Full scan for quaternion sequences
# =========================================================
print("\n" + "=" * 70)
print("NM40 KEYFRAME DATA SEARCH")
print("=" * 70)

nm40_end = nm40 + 0x78000

# Method: look for 86 consecutive 7-float groups where last 4 have norm ~1
# Try all possible starting offsets
print("Scanning for 86-bone frames (7 floats each = 2408 bytes)...")
best = []
for start in range(nm40, nm40 + 0x78000, 4):
    n_good = 0
    for bone in range(86):
        off = start + bone * 28
        if off + 28 > nm40_end:
            break
        x, y, z, qx, qy, qz, qw = struct.unpack_from('<7f', data, off)
        qnorm = math.sqrt(qx*qx + qy*qy + qz*qz + qw*qw)
        if 0.9 < qnorm < 1.1 and not math.isnan(qnorm):
            n_good += 1
        else:
            break
    if n_good >= 30:
        best.append((start - nm40, n_good))
    if len(best) > 20:
        break

print(f"Found {len(best)} runs of 30+ bone quaternion frames:")
for off, n in best[:10]:
    print(f"  NM40+0x{off:05X}: {n} consecutive bones with unit quaternions")

# Try with 86-bone frames at various offsets
print("\nTrying specific frame structures...")
for start_off in [0x4B90, 0xFDF8, 0x18EF8, 0x1FEA0, 0x2B0E0, 0x3A2D0]:
    abs_off = nm40 + start_off
    print(f"\n  NM40+0x{start_off:X}:")
    for bone in range(min(10, 86)):
        off = abs_off + bone * 28
        if off + 28 > nm40_end:
            break
        x, y, z, qx, qy, qz, qw = struct.unpack_from('<7f', data, off)
        qnorm = math.sqrt(qx*qx + qy*qy + qz*qz + qw*qw)
        print(f"    bone {bone:2d}: pos=({x:.4f},{y:.4f},{z:.4f}) quat=({qx:.4f},{qy:.4f},{qz:.4f},{qw:.4f}) norm={qnorm:.4f}")

# =========================================================
# 4) NM40: try int16 quantized keyframes
# =========================================================
print("\n" + "=" * 70)
print("NM40: INT16 QUANTIZED KEYFRAME SEARCH")
print("=" * 70)

# Try reading as int16 pairs: bone_x, bone_y, bone_z, quat_x, quat_y, quat_z, quat_w
# with scale 1/32767
print("Trying int16 frames with 86 bones, 7 int16 per bone (14 bytes)...")
data_start = nm40 + 0x3000
for start_off in range(data_start, min(data_start + 0x10000, nm40_end), 2):
    n_good = 0
    for bone in range(86):
        off = start_off + bone * 14
        if off + 14 > nm40_end:
            break
        vals = struct.unpack_from('<7h', data, off)
        qx, qy, qz, qw = vals[3]/32767.0, vals[4]/32767.0, vals[5]/32767.0, vals[6]/32767.0
        qnorm = math.sqrt(qx*qx + qy*qy + qz*qz + qw*qw)
        if 0.9 < qnorm < 1.1:
            n_good += 1
        else:
            break
    if n_good >= 30:
        print(f"  Found! data_start=0x{start_off-nm40:05X}: {n_good} bones")
        for bone in range(min(5, 86)):
            off = start_off + bone * 14
            vals = struct.unpack_from('<7h', data, off)
            x = vals[0]/1000.0
            y = vals[1]/1000.0
            z = vals[2]/1000.0
            qx = vals[3]/32767.0
            qy = vals[4]/32767.0
            qz = vals[5]/32767.0
            qw = vals[6]/32767.0
            qnorm = math.sqrt(qx*qx + qy*qy + qz*qz + qw*qw)
            print(f"    bone {bone:2d}: pos=({x:.4f},{y:.4f},{z:.4f}) quat=({qx:.4f},{qy:.4f},{qz:.4f},{qw:.4f}) norm={qnorm:.4f}")
        break

# Try 28-byte stride (7 int16 = 14 bytes, pad to 28)
print("\nTrying int16 frames with 86 bones, 14 bytes per bone...")
found_any = False
for stride in [14, 16, 20, 24, 28]:
    for start_off in range(nm40 + 0x3000, min(nm40 + 0x3000 + 0x5000, nm40_end), 2):
        n_good = 0
        for bone in range(86):
            off = start_off + bone * stride
            if off + 14 > nm40_end:
                break
            vals = struct.unpack_from('<7h', data, off)
            qx, qy, qz, qw = vals[3]/32767.0, vals[4]/32767.0, vals[5]/32767.0, vals[6]/32767.0
            qnorm = math.sqrt(qx*qx + qy*qy + qz*qz + qw*qw)
            if 0.9 < qnorm < 1.1:
                n_good += 1
            else:
                break
        if n_good >= 30:
            print(f"  stride={stride} start=0x{start_off-nm40:05X}: {n_good} bones")
            found_any = True
            if not found_any:
                break
    if found_any:
        break

if not found_any:
    print("  No int16 quaternion sequences found with 86-bone frames.")

# =========================================================
# 5) NM40: Try to understand the structure by looking at what the ANIM tracks reference
# =========================================================
print("\n" + "=" * 70)
print("ANIM TRACK VALUE ANALYSIS")
print("=" * 70)

# EragonWalkSword has tracks: bone=18 ch=4 val=232, bone=19 ch=4 val=232
# 232 = 0xE8 = size of EragonReadySword clip
# Let's check if the value is an offset into the NM40 data region

# EragonGetHitForwardSmall has: bone=18 ch=4 val=128, bone=4 ch=4 val=3
# 128 = 0x80, 3 = 0x3

# EragonAttackX (clip 17) has 17 tracks with various values
# Let me find it and check

eragon_aniz = 0x7D000
eragon_size = 0x17D38
clip_offs = []
pos = eragon_aniz
while True:
    i = data.find(b'anim', pos, eragon_aniz + eragon_size)
    if i < 0:
        break
    clip_offs.append(i)
    pos = i + 4

# Find EragonAttackX
for co in clip_offs:
    name = data[co+0x6C:co+0x6C+48].split(b'\x00')[0].decode('ascii', 'replace')
    if 'AttackX' in name and 'O' not in name and 'Knock' not in name and 'Lightning' not in name and 'Block' not in name and 'XXXX' not in name:
        hdr = struct.unpack_from('<24I', data, co)
        trk_count = hdr[11]
        bsz = hdr[7]
        track_start = hdr[12]
        actual_start = track_start if track_start > 0 and track_start < bsz else 0xB0
        
        print(f"\n  Clip '{name}' @0x{co:X}: tracks={trk_count} size={bsz}")
        
        # Scan for tracks
        off = actual_start
        recs_found = []
        while off + 8 <= bsz and len(recs_found) < trk_count:
            v = struct.unpack_from('<I', data, co + off)[0]
            lo = v & 0xFFFF
            hi = (v >> 16) & 0xFFFF
            if hi in (4, 8) and lo < 256:
                val = struct.unpack_from('<I', data, co + off + 4)[0]
                recs_found.append((lo, hi, val, off))
                off += 8
            else:
                off += 4
        
        for bone, ch, val, roff in recs_found:
            # Check if val could be an NM40 offset
            nm40_rel = val - 0x3000 if val >= 0x3000 else val
            in_nm40 = nm40 <= val < nm40 + 0x78000
            print(f"    bone={bone:3d} ch={ch} val=0x{val:08X} ({val:8d}) in_nm40={in_nm40}")
        break

# =========================================================
# 6) Check the +0x11C byte sequence more carefully
# =========================================================
print("\n" + "=" * 70)
print("NM40 +0x11C BYTE SEQUENCE - BONE MAPPING")
print("=" * 70)

# Read the full byte sequence
seq = []
for i in range(100):
    if nm40 + 0x11C + i >= len(data):
        break
    b = data[nm40 + 0x11C + i]
    seq.append(b)
    if b == 0 and i > 5:
        break

print(f"Byte sequence at +0x11C ({len(seq)} bytes):")
print(f"  {seq}")

# Check if these are bone indices
max_val = max(seq)
print(f"  Max value: {max_val}")
print(f"  Unique values: {sorted(set(seq))}")

# =========================================================
# 7) All resources summary - look for anything that could be mesh data
# =========================================================
print("\n" + "=" * 70)
print("RESOURCE TYPE SUMMARY")
print("=" * 70)

from collections import Counter
cat = Counter()
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    m = data[off:off + 4] if sz else b""
    cat[m] += 1

for k, v in sorted(cat.items(), key=lambda x: -x[1]):
    # Find first occurrence
    for idx2, lo2 in recs:
        tf2, sz2, off2, pad2 = lib_recs[idx2]
        if sz2 >= 4 and data[off2:off2+4] == k:
            print(f"  {v:4d}x {k!r:20s}  first @0x{off2:X} size=0x{sz2:X}")
            break

# =========================================================
# 8) Look at PCPB and PCIM textures to find character textures
# =========================================================
print("\n" + "=" * 70)
print("TEXTURE BLOCKS (PCPB/PCIM)")
print("=" * 70)

tex_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] in (b'PCPB', b'PCIM'):
        tex_recs.append((off, sz, idx, data[off:off+4]))

for off, sz, idx, magic in tex_recs[:10]:
    hdr = struct.unpack_from('<8I', data, off)
    name = data[off+0x20:off+0x20+32].split(b'\x00')[0]
    if not name:
        name = data[off+0x10:off+0x10+32].split(b'\x00')[0]
    print(f"  {magic!r} @0x{off:X} size=0x{sz:X} hdr={hdr[:4]} name={name!r}")
