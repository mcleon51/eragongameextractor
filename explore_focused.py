#!/usr/bin/env python3
"""Focused exploration: parent array convention, bind matrix format, NM40 keyframes"""
import struct, sys, os, math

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
# 1) Eragon hier: full parent array + bind matrix exploration
# =========================================================
aniz_off = 0x7D000
hier_off = aniz_off + 0x40
h_ver, h_bone_count, h_bind_off, h_parent_off, h_skel_off, h_tail = \
    struct.unpack_from('<6I', data, hier_off + 4)

print(f"=== Eragon HIER: {h_bone_count} bones ===")
print(f"  bind_off=+0x{h_bind_off:X}  parent_off=+0x{h_parent_off:X}")

# Full parent array
parents = list(data[hier_off + h_parent_off : hier_off + h_parent_off + h_bone_count])
print(f"\nFull parent array ({len(parents)} entries):")
for i in range(0, len(parents), 16):
    chunk = parents[i:i+16]
    print(f"  [{i:3d}-{i+len(chunk)-1:3d}]: {chunk}")

# Convention A: parent==self means root
roots_a = [i for i,p in enumerate(parents) if p == i]
print(f"\nConvention A (parent==self=root): {len(roots_a)} roots: {roots_a}")

# Convention B: parent-1 = actual parent, 0 means root
roots_b = [i for i,p in enumerate(parents) if p == 0]
print(f"Convention B (0=root, p-1=parent): {len(roots_b)} roots: {roots_b}")
print("  If B, tree would be:")
for i in range(min(30, len(parents))):
    p = parents[i]
    actual_parent = p - 1 if p > 0 else -1
    print(f"  bone {i:3d}: parent_val={p:3d} -> actual_parent={actual_parent}")

# =========================================================
# 2) Bind matrix exploration with different strides
# =========================================================
bind_base = hier_off + h_bind_off
gap = h_parent_off - h_bind_off
print(f"\nBind data region: 0x{bind_base:X} to 0x{hier_off+h_parent_off:X}")
print(f"  Gap = 0x{gap:X} = {gap} bytes, {gap/h_bone_count:.1f} bytes/bone")

# The first 48 bytes (12 floats) look like permutation matrices
# Let's look at MORE data per bone to see what the actual structure is

print("\n--- Raw bytes at bind_base, first 384 bytes (4 bones at 96 bytes) ---")
for bone in range(4):
    off = bind_base + bone * 96
    floats = struct.unpack_from('<24f', data, off)
    print(f"\n  Bone {bone} (96 bytes / 24 floats):")
    for row in range(6):
        r = floats[row*4:(row+1)*4]
        vals = ' '.join(f'{v:8.4f}' for v in r)
        print(f"    [{vals}]")

# Try 96 bytes per bone = two 4x4 matrices? Or 4x3 + 4x3?
print("\n--- Trying 96 bytes/bone: two 4x4 matrices ---")
for bone in range(5):
    m1 = struct.unpack_from('<16f', data, bind_base + bone * 96)
    m2 = struct.unpack_from('<16f', data, bind_base + bone * 96 + 64)
    print(f"\n  Bone {bone}:")
    print(f"    M1 (4x4):")
    for row in range(4):
        r = m1[row*4:(row+1)*4]
        print(f"      [{r[0]:8.4f} {r[1]:8.4f} {r[2]:8.4f} {r[3]:8.4f}]")
    print(f"    M2 (4x4):")
    for row in range(4):
        r = m2[row*4:(row+1)*4]
        print(f"      [{r[0]:8.4f} {r[1]:8.4f} {r[2]:8.4f} {r[3]:8.4f}]")

# Try 192 bytes per bone (the raw stride)
print("\n--- Trying 192 bytes/bone: three 4x4 matrices ---")
for bone in range(3):
    m1 = struct.unpack_from('<16f', data, bind_base + bone * 192)
    m2 = struct.unpack_from('<16f', data, bind_base + bone * 192 + 64)
    m3 = struct.unpack_from('<16f', data, bind_base + bone * 192 + 128)
    print(f"\n  Bone {bone}:")
    for mi, m in enumerate([m1, m2, m3]):
        print(f"    M{mi+1}: {' '.join(f'{v:8.4f}' for v in m[:8])}")
        print(f"         {' '.join(f'{v:8.4f}' for v in m[8:16])}")

# =========================================================
# 3) Let's also check bind data as int16 pairs with different strides
# =========================================================
print("\n--- Bind data as u16 values, stride=16 bytes (8 u16 per bone) ---")
for bone in range(10):
    vals = struct.unpack_from('<8H', data, bind_base + bone * 16)
    print(f"  Bone {bone:3d}: {vals}")

print("\n--- Bind data as u16 values, stride=32 bytes (16 u16 per bone) ---")
for bone in range(5):
    vals = struct.unpack_from('<16H', data, bind_base + bone * 32)
    print(f"  Bone {bone:3d}: {vals}")

# =========================================================
# 4) NM40: try to decode the table at +0xB8 with different interpretations
# =========================================================
nm40 = 0x5000
print("\n" + "=" * 70)
print("NM40 @0x5000 table exploration")
print("=" * 70)

# The region from +0xB8 to +0x11C has a specific pattern
# Let's dump more data from +0xB8
print("\nRaw bytes at +0xB8:")
for i in range(32):
    b = data[nm40 + 0xB8 + i]
    print(f"  +0x{0xB8+i:03X}: 0x{b:02X} ({b:3d}) '{chr(b) if 32<=b<127 else '.'}'")

# The region at +0x11C looks like ASCII: 0x00 0x01 0x02 0x21...
# And at +0x120: 0x22 0x23 0x24 0x25...
# These are incrementing bytes: 0x00, 0x01, 0x02, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x29, 0x2A, 0x2B, 0x2C, 0x2F...
# Wait no: 0x00 0x01 0x02 0x01 0x00 ... let me re-read

print("\n--- Byte-level dump at +0x11C ---")
for i in range(32):
    b = data[nm40 + 0x11C + i]
    print(f"  +0x{0x11C+i:03X}: 0x{b:02X} ({b:3d})")

# =========================================================
# 5) NM40: Look for a string table or clip name list
# =========================================================
print("\n--- Searching for ASCII strings in NM40 ---")
# Scan for printable ASCII runs
i = 0
nm40_end = nm40 + 0x78000
strings_found = []
current = b""
start = 0
while nm40 + i < nm40_end:
    b = data[nm40 + i]
    if 32 <= b < 127:
        if not current:
            start = i
        current += bytes([b])
    else:
        if len(current) >= 4:
            strings_found.append((start, current.decode('ascii', 'replace')))
        current = b""
    i += 1

print(f"Found {len(strings_found)} strings >= 4 chars:")
for off, s in strings_found[:30]:
    print(f"  +0x{off:05X}: '{s}'")

# =========================================================
# 6) NM40: Try to understand +0x28/+0x2C vs +0x34/+0x38
# =========================================================
print("\n--- NM40 header field correlations ---")
nm40_blocks = [
    (0x5000, 0x78000, "Eragon", 220, 86),
    (0x3FF000, 0x7C000, "Murtagh", 191, 86),
    (0x6E5000, 0x9C000, "Saphira", 7, 97),
    (0x921000, 0x1C000, "Urgal1", 153, 59),
    (0xA7C000, 0x17000, "Urgal2", 152, 59),
    (0xBB9000, 0x1C000, "Urgal3", 155, 59),
    (0xCF8000, 0x17000, "UrgalMarksman", 122, 59),
]
print(f"{'Name':15s} {'NM40Size':>10s} {'Clips':>6s} {'Bones':>6s} {'+08lo':>6s} {'+08hi':>6s} {'+28':>8s} {'+2C':>10s} {'+34':>6s} {'+38':>6s} {'+3C':>6s}")
for nm40, nm40_sz, name, nclips, nbones in nm40_blocks:
    hdr = struct.unpack_from('<16I', data, nm40)
    lo8 = hdr[2] & 0xFFFF
    hi8 = (hdr[2] >> 16) & 0xFFFF
    print(f"{name:15s} {nm40_sz:10d} {nclips:6d} {nbones:6d} {lo8:6d} {hi8:6d} {hdr[10]:8d} {hdr[11]:10d} {hdr[13]:6d} {hdr[14]:6d} {hdr[15]:6d}")

# Key correlations:
print("\nRatios:")
for nm40, nm40_sz, name, nclips, nbones in nm40_blocks:
    hdr = struct.unpack_from('<16I', data, nm40)
    print(f"  {name:15s}: +34/clips={hdr[13]/nclips:.2f}  +38/clips={hdr[14]/nclips:.2f}  +34/bones={hdr[13]/nbones:.2f}  +38/bones={hdr[14]/nbones:.2f}")
    print(f"  {'':15s}: +2C/+28={hdr[11]/max(1,hdr[10]):.2f}  +08lo/bones={hdr[2]&0xFFFF}/{nbones}={(hdr[2]&0xFFFF)/nbones:.2f}  +08hi/bones={(hdr[2]>>16)}/{nbones}={(hdr[2]>>16)/nbones:.2f}")

# =========================================================
# 7) Deeper look at ANIM clip headers
# =========================================================
print("\n" + "=" * 70)
print("ANIM CLIP FULL HEADERS")
print("=" * 70)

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

# Print full header for first 10 clips
for clip_off in clip_offs[:10]:
    hdr = struct.unpack_from('<24I', data, clip_off)
    name = data[clip_off + 0x6C:clip_off + 0x6C + 48].split(b'\x00')[0].decode('ascii', 'replace')
    print(f"\n  Clip '{name}' @0x{clip_off:X}:")
    for i in range(24):
        v = hdr[i]
        fv = struct.unpack_from('<f', data, clip_off + i*4)[0]
        if 0.001 < abs(fv) < 10000 and v != 0 and v != 0xFFFFFFFF:
            print(f"    +0x{i*4:02X} = 0x{v:08X} ({v:12d}) float={fv:.6f}")
        else:
            print(f"    +0x{i*4:02X} = 0x{v:08X} ({v:12d})")

# =========================================================
# 8) Look for keyframe data after the track records
# =========================================================
print("\n" + "=" * 70)
print("ANIM CLIP: track record + post-track data analysis")
print("=" * 70)

# The original report says track records start at the offset in +0x30
# Let me look at what +0x30 actually contains for each clip
for clip_off in clip_offs[:5]:
    hdr = struct.unpack_from('<24I', data, clip_off)
    name = data[clip_off + 0x6C:clip_off + 0x6C + 48].split(b'\x00')[0].decode('ascii', 'replace')
    trk_start_rel = hdr[12]  # +0x30
    trk_count = hdr[11]       # +0x2C
    bsz = hdr[7]              # +0x1C
    print(f"\n  Clip '{name}' @0x{clip_off:X}:")
    print(f"    +0x30 (track_area_start) = 0x{trk_start_rel:X} ({trk_start_rel})")
    print(f"    +0x2C (track_count) = {trk_count}")
    print(f"    +0x1C (block_size) = {bsz} (0x{bsz:X})")
    
    # Read track records starting at the given offset
    actual_start = trk_start_rel if trk_start_rel > 0 and trk_start_rel < bsz else 0xB0
    print(f"    Actual track start: +0x{actual_start:X}")
    
    # Read track records using the original parser's approach
    off = actual_start
    recs = []
    while off + 8 <= bsz:
        v = struct.unpack_from('<I', data, clip_off + off)[0]
        lo = v & 0xFFFF
        hi = (v >> 16) & 0xFFFF
        if hi in (4, 8) and lo < 256:
            val = struct.unpack_from('<I', data, clip_off + off + 4)[0]
            recs.append((lo, hi, val, off))
            off += 8
        else:
            off += 4
        if len(recs) >= 20:
            break
    for bone, ch, val, roff in recs:
        print(f"    track @+0x{roff:X}: bone={bone:3d} ch={ch} val=0x{val:08X} ({val})")
    
    # Also dump raw bytes from track start area
    print(f"    Raw bytes at +0x{actual_start:X}:")
    for i in range(min(4, trk_count)):
        rb = data[clip_off + actual_start + i*8 : clip_off + actual_start + (i+1)*8]
        print(f"      +0x{actual_start+i*8:03X}: {' '.join(f'{b:02X}' for b in rb)}")
