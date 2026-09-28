#!/usr/bin/env python3
"""Deep exploration: hier bind data, NM40 internal structure, BSH meshes"""
import struct, sys, os, math

WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(WAD, "rb") as f:
    data = f.read()

# =========================================================
# 1) Parse wad directory
# =========================================================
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
# 2) Eragon ANIZ @0x7D000 - decode hier bind matrices
# =========================================================
print("=" * 70)
print("HIER BIND DATA for Eragon (86 bones)")
print("=" * 70)

aniz_off = 0x7D000
hier_off = aniz_off + 0x40  # hier sub-block at +0x40 from aniz

# hier header
h_magic = data[hier_off:hier_off+4]
h_ver, h_bone_count, h_bind_off, h_parent_off, h_skel_off, h_tail = \
    struct.unpack_from('<6I', data, hier_off + 4)
print(f"hier magic={h_magic} ver={h_ver} bones={h_bone_count}")
print(f"  bind_off=+0x{h_bind_off:X}  parent_off=+0x{h_parent_off:X}  skel_off=+0x{h_skel_off:X}")

bind_base = hier_off + h_bind_off
print(f"  bind data starts at 0x{bind_base:X}")

# 4x3 bind matrix per bone = 12 floats = 48 bytes
# Verify: 86 bones * 48 = 4128 bytes
# bind_off = 0x40, parent_off = 0x40C0, gap = 0x4080 = 16512 bytes
# 16512 / 48 = 344 ... not 86
# So each bind matrix might not be 48 bytes or there's more data

# Let's try to read 4x3 matrices and see if they look like transforms
print("\nFirst 5 bind matrices (4x3 = 12 floats each):")
for bone in range(5):
    m = struct.unpack_from('<12f', data, bind_base + bone * 48)
    print(f"  bone {bone}:")
    print(f"    [{m[0]:10.6f} {m[1]:10.6f} {m[2]:10.6f} {m[3]:10.6f}]")
    print(f"    [{m[4]:10.6f} {m[5]:10.6f} {m[6]:10.6f} {m[7]:10.6f}]")
    print(f"    [{m[8]:10.6f} {m[9]:10.6f} {m[10]:10.6f} {m[11]:10.6f}]")

# Check if the gap between bind_off and parent_off contains exactly bone_count matrices
gap = h_parent_off - h_bind_off
stride = gap // h_bone_count
print(f"\n  gap between bind and parent = 0x{gap:X} = {gap}")
print(f"  if stride=48: {gap}/{48} = {gap/48}")
print(f"  if stride=64: {gap}/{64} = {gap/64}")
print(f"  stride (gap/bones) = {stride}")

# Let's try 4x4 matrices (16 floats = 64 bytes) since stride seems to be 64
if stride == 64:
    print(f"\nTrying 4x4 bind matrices (stride=64):")
    for bone in range(5):
        m = struct.unpack_from('<16f', data, bind_base + bone * 64)
        print(f"  bone {bone}:")
        for row in range(4):
            r = m[row*4:(row+1)*4]
            print(f"    [{r[0]:10.6f} {r[1]:10.6f} {r[2]:10.6f} {r[3]:10.6f}]")
        # Check if it looks like a valid transform (bottom row ~ 0,0,0,1)
        print(f"    det check: bottom row = ({m[12]:.4f}, {m[13]:.4f}, {m[14]:.4f}, {m[15]:.4f})")

# Read parent array
parents = list(data[hier_off + h_parent_off : hier_off + h_parent_off + h_bone_count])
print(f"\nParent array ({len(parents)} bones):")
print(f"  First 30: {parents[:30]}")
print(f"  Roots (parent=0xFF or parent==self): {[i for i,p in enumerate(parents) if p == 0xFF or p == i]}")

# =========================================================
# 3) Decode parent array properly - check for root convention
# =========================================================
# bone 0 parent is 0 - is it self-referencing root?
print(f"\n  bone 0 parent = {parents[0]}")
# bone 1 parent = 1? No: parents[1] = 1 means parent=1 which is itself? 
# Actually from report: first 24 = [0, 1, 2, 2, 2, 5, 6, 6, 6, 9, 10, 10, 10, ...]
# So bone 0 has parent 0 (root), bone 1 has parent 1 (self=root?), 
# Wait - parent array indices: bone 1 has parent value 1... that's self.
# This must mean parent value - 1 = actual parent, or root bones have parent = bone_idx
# Or maybe parent[0] = 0 means root (sentinel), parent[1] = 1 means root too
print(f"\nPossible roots (parent==bone_idx): {[i for i,p in enumerate(parents) if p == i]}")

# =========================================================
# 4) Check the space between ANIZ blocks for NM40
# =========================================================
print("\n" + "=" * 70)
print("NM40 <-> ANIZ SPACING ANALYSIS")
print("=" * 70)

nm40_aniz_pairs = [
    (0x5000, 0x78000, 0x7D000, "Eragon"),    # NM40 @0x5000, ANIZ @0x7D000
    (0x3FF000, 0x7C000, 0x47B000, "Murtagh"), # NM40 @0x3FF000, ANIZ @0x47B000
    (0x6E5000, 0x9C000, 0x781000, "Saphira"),
    (0x921000, 0x1C000, 0x93D000, "Urgal1"),
    (0xA7C000, 0x17000, 0xA93000, "Urgal2"),
    (0xBB9000, 0x1C000, 0xBD5000, "Urgal3"),
    (0xCF8000, 0x17000, 0xD0F000, "UrgalMarksman"),
]
for nm40, nm40_sz, aniz, name in nm40_aniz_pairs:
    gap = aniz - (nm40 + nm40_sz)
    print(f"  {name:15s}: NM40 @0x{nm40:X} size=0x{nm40_sz:X} ends=0x{nm40+nm40_sz:X}  ANIZ @0x{aniz:X}  gap=0x{gap:X} ({gap})")

# =========================================================
# 5) NM40 header analysis across all 7 blocks
# =========================================================
print("\n" + "=" * 70)
print("NM40 HEADER COMPARISON")
print("=" * 70)

nm40_blocks = [
    (0x5000, 0x78000, "Eragon"),
    (0x3FF000, 0x7C000, "Murtagh"),
    (0x6E5000, 0x9C000, "Saphira"),
    (0x921000, 0x1C000, "Urgal1"),
    (0xA7C000, 0x17000, "Urgal2"),
    (0xBB9000, 0x1C000, "Urgal3"),
    (0xCF8000, 0x17000, "UrgalMarksman"),
]

for nm40, nm40_sz, name in nm40_blocks:
    hdr = struct.unpack_from('<16I', data, nm40)
    lo8 = hdr[2] & 0xFFFF
    hi8 = (hdr[2] >> 16) & 0xFFFF
    lo20 = hdr[8] & 0xFFFF
    hi20 = (hdr[8] >> 16) & 0xFFFF
    lo24 = hdr[9] & 0xFFFF
    hi24 = (hdr[9] >> 16) & 0xFFFF
    print(f"  {name:15s}: +0x08=({lo8},{hi8}) +0x20=({lo20},{hi20}) +0x24=({lo24},{hi24}) "
          f"+0x28=0x{hdr[10]:X} +0x2C=0x{hdr[11]:X} +0x34={hdr[13]} +0x38={hdr[14]} +0x3C={hdr[15]}")

# =========================================================
# 6) Check BSH mesh blocks
# =========================================================
print("\n" + "=" * 70)
print("BSH MESH BLOCKS")
print("=" * 70)

bsh_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'BSH\x00':
        bsh_recs.append((off, sz, idx))

for off, sz, idx in bsh_recs:
    print(f"\n  BSH @0x{off:X} size=0x{sz:X} ({sz} bytes)")
    # Read header
    hdr = struct.unpack_from('<32I', data, off)
    for i in range(min(32, 32)):
        v = hdr[i]
        f = struct.unpack_from('<f', data, off + i*4)[0]
        tag = ""
        if 0.001 < abs(f) < 1000 and v != 0:
            tag = f" float={f:.4f}"
        if i < 8 or (v != 0 and v != 0xFFFFFFFF):
            print(f"    +0x{i*4:02X} = 0x{v:08X} ({v:12d}){tag}")

# =========================================================
# 7) Check the region BEFORE NM40 for Eragon - maybe more data
# =========================================================
print("\n" + "=" * 70)
print("LOOKING FOR VERTEX DATA IN NM40 (Eragon)")
print("=" * 70)

# The data at NM40+0x3000 had pairs of u16 values.
# Let's check if the NM40 has sub-blocks. The +0x0C-0x1C are 4 floats: 1.0,1.0,1.0,1.0,3.0
# These look like bounding box scale/offset or quantization parameters.
# 1.0 could be scale, 3.0 could be something else

# Let me try interpreting +0x0C-0x1C as 5 floats
scale_vals = struct.unpack_from('<5f', data, nm40_off + 0x0C)
print(f"NM40 @0x{nm40_off:X} scale/quantization floats: {scale_vals}")

# Let's check +0x28 (offset_to_data) and +0x2C (data_size) more carefully
# for all NM40 blocks
print("\nData region sizes:")
for nm40, nm40_sz, name in nm40_blocks:
    hdr = struct.unpack_from('<16I', data, nm40)
    data_off = hdr[10]
    data_sz = hdr[11]
    print(f"  {name:15s}: data @+0x{data_off:X} size=0x{data_sz:X} ({data_sz})")

# =========================================================
# 8) Look deeper into NM40 Eragon data region
# =========================================================
nm40_off = 0x5000
print("\n\nNM40 Eragon deep data analysis:")
print("  +0x3000 region seems to contain pairs of u16 bone indices")
print("  Let's check if it's a bone hierarchy/table")

# Read the u16 pairs at +0x3000
data_off = 0x3000
pairs = []
for i in range(100):
    a, b = struct.unpack_from('<HH', data, nm40_off + data_off + i*4)
    pairs.append((a, b))
print(f"\n  First 50 u16 pairs at +0x3000:")
for i, (a, b) in enumerate(pairs[:50]):
    print(f"    [{i:3d}] ({a:5d}, {b:5d})")

# The pattern looks like a hierarchy tree: parent-child pairs
# Let's verify: count unique values
all_vals = set()
for a, b in pairs:
    all_vals.add(a)
    all_vals.add(b)
print(f"\n  Unique values in first 50 pairs: {sorted(all_vals)}")
print(f"  Max value: {max(all_vals)}")

# Try to interpret as parent-child hierarchy
print("\n  Interpreting as parent->child pairs:")
children_of = {}
for i, (parent, child) in enumerate(pairs):
    if parent not in children_of:
        children_of[parent] = []
    children_of[parent].append(child)
for k in sorted(children_of.keys())[:15]:
    print(f"    bone {k}: children={children_of[k]}")

# =========================================================
# 9) Look at data at NM40+0xB8 region (table with u16,u16,u32?)
# =========================================================
print("\n" + "=" * 70)
print("NM40 @0xB8 region analysis")
print("=" * 70)

# This region had patterns like u16, u16, u32
for i in range(20):
    a, b = struct.unpack_from('<HH', data, nm40_off + 0xB8 + i*4)
    print(f"  +0x{0xB8+i*4:03X}: u16=({a:5d}, {b:5d})")

# And then at +0xCC there was u32 followed by u16,u16
print("\n  Region at +0xCC:")
for i in range(20):
    v = struct.unpack_from('<I', data, nm40_off + 0xCC + i*4)[0]
    print(f"  +0x{0xCC+i*4:03X}: 0x{v:08X} ({v})")
