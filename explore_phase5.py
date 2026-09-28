#!/usr/bin/env python3
"""Phase 5: Decode ANIM ch=4 keyframe format + ARPC sub-block analysis"""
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

nm40 = 0x5000
nm40_data_off = 0x3000  # relative to nm40

# =========================================================
# 1) Eragon clip: parse tracks at +0x11C with 24-byte records
# =========================================================
print("=" * 70)
print("ERAGON CLIPS: PARSE TRACKS AT CORRECT OFFSET")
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

# Parse each clip properly
clips = []
for co in clip_offs:
    name = data[co+0x6C:co+0x6C+48].split(b'\x00')[0].decode('ascii', 'replace')
    if not name:
        continue
    hdr = struct.unpack_from('<24I', data, co)
    bsz = hdr[7]
    trk_count = hdr[11]
    trk_off = hdr[13]  # +0x34 = track data offset
    timing_count = hdr[6]  # +0x18
    
    tracks = []
    for t in range(trk_count):
        t_off = co + trk_off + t * 24
        if t_off + 8 > co + bsz:
            break
        bone = struct.unpack_from('<H', data, t_off)[0]
        ch = struct.unpack_from('<H', data, t_off + 2)[0]
        val = struct.unpack_from('<I', data, t_off + 4)[0]
        tracks.append((bone, ch, val))
    
    clips.append((name, co, bsz, trk_count, tracks, trk_off, timing_count))

# Print first 30 clips
for name, co, bsz, trk_count, tracks, trk_off, timing_count in clips[:30]:
    print(f"\n  '{name}' size={bsz} tracks={trk_count} trk_off=0x{trk_off:X} timing={timing_count}")
    for bone, ch, val in tracks:
        if val == 0xFFFFFFFF:
            print(f"    bone={bone:3d} ch={ch:2d} val=NONE")
        elif ch == 8:
            f = struct.unpack('<f', struct.pack('<I', val))[0]
            print(f"    bone={bone:3d} ch={ch:2d} val={val:12d} float={f:.4f}")
        else:
            print(f"    bone={bone:3d} ch={ch:2d} val={val:12d} (0x{val:08X})")

# =========================================================
# 2) Collect all unique ch=4 values and their bones
# =========================================================
print("\n" + "=" * 70)
print("ALL CH=4 TRACK VALUES (grouped by bone)")
print("=" * 70)

bone_vals = {}
for name, co, bsz, trk_count, tracks, _, _ in clips:
    for bone, ch, val in tracks:
        if ch == 4 and val != 0xFFFFFFFF and val < 0x100000:
            if bone not in bone_vals:
                bone_vals[bone] = set()
            bone_vals[bone].add(val)

for bone in sorted(bone_vals.keys()):
    vals = sorted(bone_vals[bone])
    print(f"  bone {bone:3d}: {vals}")

# =========================================================
# 3) Check if ch=4 val correlates with clip size or frame count
# =========================================================
print("\n" + "=" * 70)
print("CH=4 VALUES vs CLIP PROPERTIES")
print("=" * 70)

# For each clip with ch=4 tracks, check if val relates to timing_count or bsz
for name, co, bsz, trk_count, tracks, trk_off, timing_count in clips:
    ch4_tracks = [(b, c, v) for b, c, v in tracks if c == 4 and v != 0xFFFFFFFF and v < 0x100000]
    if ch4_tracks:
        vals = [v for _, _, v in ch4_tracks]
        print(f"  '{name}' bsz={bsz:5d} timing={timing_count:3d} tracks={trk_count:2d} ch4_vals={vals}")

# =========================================================
# 4) NM40: Try to find per-bone keyframe offset table
#    Look at +0x138 region as 86 entries of some struct
# =========================================================
print("\n" + "=" * 70)
print("NM40: PER-BONE STRUCT AT +0x138")
print("=" * 70)

# The +0x138 region has interesting values.
# Let's check if there's a per-bone table with entries that include
# an offset into the +0x3000 data block

# Read 86 entries of 16 bytes each starting at +0x138
# That's 86 * 16 = 1376 bytes, ending at +0x138 + 1376 = +0x6A0
# Which is well before +0x3000

# Actually, let's check what size entries make sense
# Total bytes from +0x138 to +0x3000: 0x3000 - 0x138 = 0x2EC8 = 11976
# If 86 bones: 11976 / 86 = 139.25 bytes per bone (not clean)
# If we subtract some header: (11976 - X) / 86 = integer
# Try X=8: 11968 / 86 = 139.16... no
# Try X=40: 11936 / 86 = 138.79... no
# Try different bone counts:
for nbones in range(80, 90):
    for entry_size in [8, 10, 12, 14, 16, 18, 20, 24, 28, 32]:
        total = nbones * entry_size
        if abs(total - 11976) < 50:
            print(f"  {nbones} bones * {entry_size} bytes = {total} (vs 11976, diff={11976-total})")

# Try reading as per-bone entries with different strides
# Check if the first entry has recognizable data
print("\n  Reading +0x138 as 86 entries of 16 bytes:")
for i in range(5):
    off = nm40 + 0x138 + i * 16
    vals = struct.unpack_from('<4I', data, off)
    fvals = struct.unpack_from('<4f', data, off)
    print(f"    [{i}] u32={[f'0x{v:X}' for v in vals]} f={[round(f,4) for f in fvals]}")

print("\n  Reading +0x138 as 86 entries of 12 bytes:")
for i in range(5):
    off = nm40 + 0x138 + i * 12
    vals = struct.unpack_from('<3I', data, off)
    fvals = struct.unpack_from('<3f', data, off)
    print(f"    [{i}] u32={[f'0x{v:X}' for v in vals]} f={[round(f,4) for f in fvals]}")

print("\n  Reading +0x138 as 86 entries of 8 bytes:")
for i in range(5):
    off = nm40 + 0x138 + i * 8
    vals = struct.unpack_from('<2I', data, off)
    fvals = struct.unpack_from('<2f', data, off)
    print(f"    [{i}] u32={[f'0x{v:X}' for v in vals]} f={[round(f,4) for f in fvals]}")

# =========================================================
# 5) ARPC: analyze first few sub-blocks
# =========================================================
print("\n" + "=" * 70)
print("ARPC: FIRST SUB-BLOCK ANALYSIS")
print("=" * 70)

arpc_off = 0xE2F000
n_subs = struct.unpack_from('<I', data, arpc_off + 0x0C)[0]

# Parse sub-block table
sub_table = []
for i in range(n_subs):
    entry_off = arpc_off + 0x20 + i * 8
    sub_id = struct.unpack_from('<I', data, entry_off)[0]
    sub_off = struct.unpack_from('<I', data, entry_off + 4)[0]
    sub_table.append((sub_id, sub_off))

# Analyze first 5 non-empty sub-blocks
analyzed = 0
for i, (sub_id, sub_off) in enumerate(sub_table):
    abs_off = arpc_off + sub_off
    if abs_off + 16 > arpc_off + 0x9C000:
        continue
    
    # Check if sub-block has meaningful data
    magic = data[abs_off:abs_off+4]
    if magic == b'\x00\x00\x00\x00':
        # Check if there's a size field
        sz = struct.unpack_from('<I', data, abs_off + 4)[0]
        if sz == 0:
            continue
    
    print(f"\n  Sub[{i}] id={sub_id} offset=0x{sub_off:X}:")
    
    # Dump first 64 bytes
    for j in range(16):
        pos = abs_off + j * 4
        if pos + 4 > arpc_off + 0x9C000:
            break
        v = struct.unpack_from('<I', data, pos)[0]
        f = struct.unpack_from('<f', data, pos)[0]
        f_ok = -100 < f < 100 and not math.isnan(f) and f != 0
        tag = f" f={f:.4f}" if f_ok else ""
        print(f"    +0x{j*4:02X}: 0x{v:08X} ({v:10d}){tag}")
    
    analyzed += 1
    if analyzed >= 5:
        break

# =========================================================
# 6) ARPC: find 'anim' sub-blocks within ARPC
# =========================================================
print("\n" + "=" * 70)
print("ARPC: SEARCH FOR ANIM SUB-BLOCKS")
print("=" * 70)

for i, (sub_id, sub_off) in enumerate(sub_table):
    abs_off = arpc_off + sub_off
    if abs_off + 4 > arpc_off + 0x9C000:
        continue
    magic = data[abs_off:abs_off+4]
    if magic == b'anim':
        # This is an anim sub-block within ARPC
        name_start = abs_off + 0x6C
        name = data[name_start:name_start+48].split(b'\x00')[0].decode('ascii', 'replace')
        hdr = struct.unpack_from('<24I', data, abs_off)
        print(f"  Sub[{i}] id={sub_id} name='{name}' bsz={hdr[7]} tracks={hdr[11]}")
        
        # Parse tracks
        trk_off = hdr[13]
        trk_count = hdr[11]
        for t in range(min(trk_count, 5)):
            t_off = abs_off + trk_off + t * 24
            if t_off + 8 > abs_off + hdr[7]:
                break
            bone = struct.unpack_from('<H', data, t_off)[0]
            ch = struct.unpack_from('<H', data, t_off + 2)[0]
            val = struct.unpack_from('<I', data, t_off + 4)[0]
            print(f"    bone={bone:3d} ch={ch:2d} val={val:12d} (0x{val:08X})")
        
        if i > 30:  # Don't search too far
            break

# =========================================================
# 7) NM40: binary tree interpretation - verify parent relationships
# =========================================================
print("\n" + "=" * 70)
print("NM40 BINARY TREE: PARENT-CHILD VERIFICATION")
print("=" * 70)

# Read the binary tree from NM40+0x3000
# Each pair (left, right) means: parent has left child and right child
# Let's find the root and build the tree

tree_off = nm40 + nm40_data_off
pairs = []
for i in range(86):  # Eragon has 86 bones
    left, right = struct.unpack_from('<HH', data, tree_off + i * 4)
    pairs.append((left, right))

# Find all bones that appear as children
children = set()
for left, right in pairs:
    children.add(left)
    children.add(right)

# Find root (bone that never appears as a child)
all_bones = set(range(86))
roots = all_bones - children
print(f"  Potential roots (never a child): {sorted(roots)}")

# Build tree from pairs
# Each pair i means: bone i has children pairs[i]
# But we need to know which pairs are "active"
# Let's check if the pairs form a valid binary tree

# Actually, let's check: do the pairs match the known parent array?
# Eragon parent array (convention B: 0=root, p-1=parent)
aniz_off = 0x7D000
hier_off = aniz_off + 0x40
h_ver, h_bone_count, h_bind_off, h_parent_off, h_skel_off, h_tail = \
    struct.unpack_from('<6I', data, hier_off + 4)
parents_b = list(data[hier_off + h_parent_off : hier_off + h_parent_off + h_bone_count])
parents_actual = [p - 1 if p > 0 else -1 for p in parents_b]

# Build children list from parent array
children_of = {}
for i, p in enumerate(parents_actual):
    if p not in children_of:
        children_of[p] = []
    children_of[p].append(i)

print(f"\n  Known hierarchy (root has parent=-1):")
for p in sorted(children_of.keys()):
    if p == -1:
        print(f"    root -> {children_of[p]}")
    else:
        print(f"    bone {p} -> {children_of[p]}")

# Check if any binary tree pair matches a parent-child relationship
print(f"\n  Checking NM40 pairs against known hierarchy:")
matches = 0
for i, (left, right) in enumerate(pairs):
    if left < 86 and right < 86:
        # Check if (i, left) or (i, right) is a known parent-child pair
        if i in children_of and left in children_of[i]:
            matches += 1
            print(f"    pair[{i}] ({left},{right}): bone {i} is parent of bone {left} ✓")
        if i in children_of and right in children_of[i]:
            matches += 1
            print(f"    pair[{i}] ({left},{right}): bone {i} is parent of bone {right} ✓")
        # Also check reverse
        if left in children_of and i in children_of[left]:
            matches += 1
            print(f"    pair[{i}] ({left},{right}): bone {left} is parent of bone {i} ✓")
        if right in children_of and i in children_of[right]:
            matches += 1
            print(f"    pair[{i}] ({left},{right}): bone {right} is parent of bone {i} ✓")

print(f"  Total matches: {matches}")

# =========================================================
# 8) NM40: check if pairs are actually keyframe offsets
# =========================================================
print("\n" + "=" * 70)
print("NM40: PAIRS AS KEYFRAME OFFSETS")
print("=" * 70)

# Maybe the pairs encode (start_frame, end_frame) or (keyframe_offset, keyframe_count)
# Let's check the values
print("First 20 pairs as (u16, u16):")
for i in range(20):
    left, right = pairs[i]
    print(f"  [{i:3d}] ({left:5d}, {right:5d})")

# Check if left values are sequential
left_vals = [p[0] for p in pairs[:86]]
right_vals = [p[1] for p in pairs[:86]]
print(f"\n  Left values range: {min(left_vals)} to {max(left_vals)}")
print(f"  Right values range: {min(right_vals)} to {max(right_vals)}")

# Check if the pairs form a contiguous range
all_vals = set()
for l, r in pairs[:86]:
    all_vals.add(l)
    all_vals.add(r)
print(f"  Unique values in pairs: {len(all_vals)} (expected 86 for 86 bones)")
print(f"  Max value in pairs: {max(all_vals)}")

# =========================================================
# 9) NM40: check if data at +0x3000 encodes per-bone track info
#    with stride matching the header values
# =========================================================
print("\n" + "=" * 70)
print("NM40: CHECK HEADER VALUES AS STRIDES/SIZES")
print("=" * 70)

# NM40 header:
# +0x08: lo16=75, hi16=29
# +0x30: 64
# +0x34: 204
# +0x38: 1740
# +0x3C: 184

# Check if 204 is the number of keyframe records
# And 1740 is the total data size
# And 184 is the number of animated bones

# 1740 / 204 = 8.53 bytes per record (not clean)
# 1740 / 86 = 20.23 bytes per bone (not clean)
# 204 / 26 = 7.85 (not clean, where 26 is animated bone count)

# What if the data at +0x3000 has a specific structure?
# Let's check if the first 204 bytes contain something meaningful
print("  First 204 bytes of NM40 data (+0x3000) as u16 pairs:")
for i in range(25):
    left, right = struct.unpack_from('<HH', data, nm40 + nm40_data_off + i * 4)
    print(f"    [{i:3d}] ({left:5d}, {right:5d})")

# Check if there's a pattern: maybe (bone_idx, track_offset)
print("\n  First 204 bytes as (bone_idx, offset) pairs:")
for i in range(25):
    bone_idx, offset = struct.unpack_from('<HH', data, nm40 + nm40_data_off + i * 4)
    if bone_idx < 86:
        print(f"    [{i:3d}] bone={bone_idx:3d} offset={offset:5d} (0x{offset:04X})")

# =========================================================
# 10) NM40: check if the data block has a simple structure
#     like: header_table + keyframe_data
# =========================================================
print("\n" + "=" * 70)
print("NM40: DATA BLOCK STRUCTURE")
print("=" * 70)

# The data block is 0x75000 - 0x3000 = 0x72000 = 466944 bytes
# Let's look for patterns in the first 1000 bytes

# Check if the data has a repeating structure
print("  Checking for repeating u32 patterns...")
for stride in [4, 8, 12, 16, 20, 24]:
    base = struct.unpack_from('<I', data, nm40 + nm40_data_off)[0]
    matches = 0
    for i in range(1, 100):
        v = struct.unpack_from('<I', data, nm40 + nm40_data_off + i * stride)[0]
        if v == base:
            matches += 1
    if matches > 3:
        print(f"    stride={stride}: {matches} matches for first value 0x{base:X}")

# Check if the data has floating point sequences
print("\n  Checking for float sequences in first 500 bytes...")
float_count = 0
for i in range(0, 500, 4):
    f = struct.unpack_from('<f', data, nm40 + nm40_data_off + i)[0]
    if -100 < f < 100 and not math.isnan(f) and f != 0:
        float_count += 1
print(f"    Floats in range [-100,100]: {float_count} out of 125")

# =========================================================
# 11) Look for keyframe data within ARPC sub-blocks
# =========================================================
print("\n" + "=" * 70)
print("ARPC: LOOK FOR KEYFRAME DATA IN SUB-BLOCKS")
print("=" * 70)

# Check sub-blocks that are large enough to contain keyframe data
for i, (sub_id, sub_off) in enumerate(sub_table):
    abs_off = arpc_off + sub_off
    if abs_off + 8 > arpc_off + 0x9C000:
        continue
    
    # Get sub-block size (try different interpretations)
    magic = data[abs_off:abs_off+4]
    sz_field = struct.unpack_from('<I', data, abs_off + 4)[0]
    
    # Check if sz_field looks like a size
    if 100 < sz_field < 100000:
        # This sub-block has data
        # Check for anim magic within
        for check_off in range(0, min(sz_field, 200), 4):
            if abs_off + check_off + 4 > arpc_off + 0x9C000:
                break
            check_magic = data[abs_off + check_off:abs_off + check_off + 4]
            if check_magic == b'anim':
                name_start = abs_off + check_off + 0x6C
                if name_start + 48 <= arpc_off + 0x9C000:
                    name = data[name_start:name_start+48].split(b'\x00')[0].decode('ascii', 'replace')
                    if name and len(name) > 2:
                        anim_hdr = struct.unpack_from('<24I', data, abs_off + check_off)
                        print(f"  Sub[{i}] id={sub_id} @+0x{check_off:X}: anim '{name}' bsz={anim_hdr[7]} tracks={anim_hdr[11]}")
                        break

# =========================================================
# 12) Summary: what we know about ch=4 values
# =========================================================
print("\n" + "=" * 70)
print("SUMMARY: CH=4 VALUE ANALYSIS")
print("=" * 70)

# Collect all ch=4 values across all clips
all_ch4 = {}
for name, co, bsz, trk_count, tracks, _, _ in clips:
    for bone, ch, val in tracks:
        if ch == 4 and val != 0xFFFFFFFF and val < 0x100000:
            key = (bone, val)
            if key not in all_ch4:
                all_ch4[key] = []
            all_ch4[key].append(name)

print(f"  Total unique (bone, val) pairs: {len(all_ch4)}")
print(f"\n  Most common values:")
from collections import Counter
val_counter = Counter()
for (bone, val), names in all_ch4.items():
    val_counter[val] += 1
for val, count in val_counter.most_common(20):
    print(f"    val={val:6d} (0x{val:04X}): used {count} times")
