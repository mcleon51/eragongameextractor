#!/usr/bin/env python3
"""
Eragon Skeleton Parser - Phase 6: Comprehensive dump + NM40 keyframe decode attempt
Extracts: skeleton hierarchy, bind matrices, clip track data, NM40 raw data
"""
import struct, math, json, os, sys
from collections import defaultdict

WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
OUTPUT_DIR = r"C:\Users\Leon510\Desktop\Soft\Projects\Eragon Game Extractor\output"

os.makedirs(OUTPUT_DIR, exist_ok=True)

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

def invert_matrix_4x4(m):
    """Invert a 4x4 matrix (row-major, DirectX convention)"""
    inv = [0.0] * 16
    inv[0] = m[5]*m[10]*m[15] - m[5]*m[11]*m[14] - m[9]*m[6]*m[15] + m[9]*m[7]*m[14] + m[13]*m[6]*m[11] - m[13]*m[7]*m[10]
    inv[4] = -m[4]*m[10]*m[15] + m[4]*m[11]*m[14] + m[8]*m[6]*m[15] - m[8]*m[7]*m[14] - m[12]*m[6]*m[11] + m[12]*m[7]*m[10]
    inv[8] = m[4]*m[9]*m[15] - m[4]*m[11]*m[13] - m[8]*m[5]*m[15] + m[8]*m[7]*m[13] + m[12]*m[5]*m[11] - m[12]*m[7]*m[9]
    inv[12] = -m[4]*m[9]*m[14] + m[4]*m[10]*m[13] + m[8]*m[5]*m[14] - m[8]*m[6]*m[13] - m[12]*m[5]*m[10] + m[12]*m[6]*m[9]
    inv[1] = -m[1]*m[10]*m[15] + m[1]*m[11]*m[14] + m[9]*m[2]*m[15] - m[9]*m[3]*m[14] - m[13]*m[2]*m[11] + m[13]*m[3]*m[10]
    inv[5] = m[0]*m[10]*m[15] - m[0]*m[11]*m[14] - m[8]*m[2]*m[15] + m[8]*m[3]*m[14] + m[12]*m[2]*m[11] - m[12]*m[3]*m[10]
    inv[9] = -m[0]*m[9]*m[15] + m[0]*m[11]*m[13] + m[8]*m[1]*m[15] - m[8]*m[3]*m[13] - m[12]*m[1]*m[11] + m[12]*m[3]*m[9]
    inv[13] = m[0]*m[9]*m[14] - m[0]*m[10]*m[13] - m[8]*m[1]*m[14] + m[8]*m[2]*m[13] + m[12]*m[1]*m[10] - m[12]*m[2]*m[9]
    inv[2] = m[1]*m[6]*m[15] - m[1]*m[7]*m[14] - m[5]*m[2]*m[15] + m[5]*m[3]*m[14] + m[13]*m[2]*m[7] - m[13]*m[3]*m[6]
    inv[6] = -m[0]*m[6]*m[15] + m[0]*m[7]*m[14] + m[4]*m[2]*m[15] - m[4]*m[3]*m[14] - m[12]*m[2]*m[7] + m[12]*m[3]*m[6]
    inv[10] = m[0]*m[5]*m[15] - m[0]*m[7]*m[13] - m[4]*m[1]*m[15] + m[4]*m[3]*m[13] + m[12]*m[1]*m[7] - m[12]*m[3]*m[5]
    inv[14] = -m[0]*m[5]*m[14] + m[0]*m[6]*m[13] + m[4]*m[1]*m[14] - m[4]*m[2]*m[13] - m[12]*m[1]*m[6] + m[12]*m[2]*m[5]
    inv[3] = -m[1]*m[6]*m[11] + m[1]*m[7]*m[10] + m[5]*m[2]*m[11] - m[5]*m[3]*m[10] - m[9]*m[2]*m[7] + m[9]*m[3]*m[6]
    inv[7] = m[0]*m[6]*m[11] - m[0]*m[7]*m[10] - m[4]*m[2]*m[11] + m[4]*m[3]*m[10] + m[8]*m[2]*m[7] - m[8]*m[3]*m[6]
    inv[11] = -m[0]*m[5]*m[11] + m[0]*m[7]*m[9] + m[4]*m[1]*m[11] - m[4]*m[3]*m[9] - m[8]*m[1]*m[7] + m[8]*m[3]*m[5]
    inv[15] = m[0]*m[5]*m[10] - m[0]*m[6]*m[9] - m[4]*m[1]*m[10] + m[4]*m[2]*m[9] + m[8]*m[1]*m[6] - m[8]*m[2]*m[5]
    det = m[0]*inv[0] + m[1]*inv[4] + m[2]*inv[8] + m[3]*inv[12]
    if abs(det) < 1e-10:
        return None
    det = 1.0 / det
    return [v * det for v in inv]

def mat_mul(a, b):
    """Multiply two 4x4 matrices (row-major)"""
    r = [0.0] * 16
    for i in range(4):
        for j in range(4):
            r[i*4+j] = sum(a[i*4+k]*b[k*4+j] for k in range(4))
    return r

def mat_to_dict(m):
    return {"r0": m[0:4], "r1": m[4:8], "r2": m[8:12], "r3": m[12:16]}

# =========================================================
# 1) Find all ANIZ blocks (HIER is embedded inside at +0x40)
# =========================================================
print("Finding ANIZ blocks...")
aniz_blocks = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'aniz':
        aniz_blocks.append((off, sz, idx))

# dedupe by offset
aniz_blocks_sorted = sorted({a[0] for a in aniz_blocks})
print(f"Found {len(aniz_blocks_sorted)} ANIZ blocks")

# HIER is at aniz_off + 0x40 (from header field w0[3])
hier_blocks = []
for a_off in aniz_blocks_sorted:
    hier_off = a_off + 0x40
    if data[hier_off:hier_off+4] == b'hier':
        hier_blocks.append((hier_off, 0, a_off))

print(f"Found {len(hier_blocks)} HIER blocks (embedded in ANIZ)")

# =========================================================
# 3) Find all NM40 blocks
# =========================================================
print("Finding NM40 blocks...")
nm40_blocks = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'NM40':
        nm40_blocks.append((off, sz, idx))

print(f"Found {len(nm40_blocks)} NM40 blocks")

# =========================================================
# 4) Parse each skeleton (HIER + ANIZ + NM40)
# =========================================================
skeletons = []
for hier_off, hier_sz, aniz_off in hier_blocks:
    # find aniz block size
    aniz_sz = 0
    for a_off, a_sz, a_idx in aniz_blocks:
        if a_off == aniz_off:
            aniz_sz = a_sz
            break
    
    # Find the NM40 block that precedes this HIER
    nm40_off = None
    nm40_sz = None
    for n_off, n_sz, n_idx in nm40_blocks:
        if n_off < hier_off and n_off > hier_off - 0x100000:
            nm40_off = n_off
            nm40_sz = n_sz
            break
    
    # Parse HIER header
    h_ver, h_bone_count, h_bind_off, h_parent_off, h_skel_off, h_tail = \
        struct.unpack_from('<6I', data, hier_off + 4)
    
    # Determine skeleton name from ANIZ clip names
    clip_names = []
    pos = aniz_off
    while True:
        i = data.find(b'anim', pos, aniz_off + aniz_sz)
        if i < 0:
            break
        name = data[i+0x6C:i+0x6C+48].split(b'\x00')[0].decode('ascii', 'replace')
        if name:
            clip_names.append(name)
        pos = i + 4
    
    # Extract skeleton name from first clip
    skel_name = "Unknown"
    if clip_names:
        # Get common prefix
        parts = clip_names[0].split()
        if parts:
            skel_name = parts[0]
    
    skeletons.append({
        'name': skel_name,
        'hier_off': hier_off,
        'hier_sz': hier_sz,
        'aniz_off': aniz_off,
        'aniz_sz': aniz_sz,
        'nm40_off': nm40_off,
        'nm40_sz': nm40_sz,
        'bone_count': h_bone_count,
        'parent_off': h_parent_off,
        'bind_off': h_bind_off,
        'skel_off': h_skel_off,
        'clip_names': clip_names,
    })

print(f"\nFound {len(skeletons)} skeletons:")
for s in skeletons:
    print(f"  {s['name']}: {s['bone_count']} bones, {len(s['clip_names'])} clips")

# =========================================================
# 5) Parse each skeleton in detail
# =========================================================
for skel in skeletons:
    name = skel['name']
    hier_off = skel['hier_off']
    bone_count = skel['bone_count']
    
    print(f"\n{'='*70}")
    print(f"SKELETON: {name} ({bone_count} bones)")
    print(f"{'='*70}")
    
    # Parse parents (convention B: p_val-1 = parent_idx, 0 = root)
    parents_raw = list(data[hier_off + skel['parent_off'] : hier_off + skel['parent_off'] + bone_count])
    parents = [p - 1 if p > 0 else -1 for p in parents_raw]
    
    # Parse bind matrices
    bind_matrices = []
    for b in range(bone_count):
        off = hier_off + skel['bind_off'] + b * 192
        m1 = list(struct.unpack_from('<16f', data, off))
        m2 = list(struct.unpack_from('<16f', data, off + 64))
        m3 = list(struct.unpack_from('<16f', data, off + 128))
        bind_matrices.append({'m1': m1, 'm2': m2, 'm3': m3})
    
    # Extract local transforms from M1
    bone_data = []
    for b in range(bone_count):
        m1 = bind_matrices[b]['m1']
        # M1 is [R|0; tx ty tz 1] row-major
        tx, ty, tz = m1[12], m1[13], m1[14]
        # Extract rotation matrix (3x3)
        r = [m1[0], m1[1], m1[2],
             m1[4], m1[5], m1[6],
             m1[8], m1[9], m1[10]]
        # Convert to quaternion
        trace = r[0] + r[4] + r[8]
        if trace > 0:
            s = 0.5 / math.sqrt(trace + 1.0)
            qw = 0.25 / s
            qx = (r[7] - r[5]) * s
            qy = (r[2] - r[6]) * s
            qz = (r[3] - r[1]) * s
        elif r[0] > r[4] and r[0] > r[8]:
            s = 2.0 * math.sqrt(1.0 + r[0] - r[4] - r[8])
            qw = (r[7] - r[5]) / s
            qx = 0.25 * s
            qy = (r[1] + r[3]) / s
            qz = (r[2] + r[6]) / s
        elif r[4] > r[8]:
            s = 2.0 * math.sqrt(1.0 + r[4] - r[0] - r[8])
            qw = (r[2] - r[6]) / s
            qx = (r[1] + r[3]) / s
            qy = 0.25 * s
            qz = (r[5] + r[7]) / s
        else:
            s = 2.0 * math.sqrt(1.0 + r[8] - r[0] - r[4])
            qw = (r[3] - r[1]) / s
            qx = (r[2] + r[6]) / s
            qy = (r[5] + r[7]) / s
            qz = 0.25 * s
        
        bone_data.append({
            'index': b,
            'parent': parents[b],
            'position': [tx, ty, tz],
            'rotation_quat': [qx, qy, qz, qw],
            'm1': bind_matrices[b]['m1'],
            'm2_inv': bind_matrices[b]['m2'],
        })
    
    # Print bone hierarchy
    print(f"\n  Hierarchy:")
    for b in bone_data:
        indent = "    "
        # Count depth
        depth = 0
        p = b['parent']
        while p >= 0:
            depth += 1
            p = bone_data[p]['parent']
        indent += "  " * depth
        pos = b['position']
        rot = b['rotation_quat']
        print(f"{indent}bone {b['index']:3d} parent={b['parent']:3d} pos=({pos[0]:.4f},{pos[1]:.4f},{pos[2]:.4f}) quat=({rot[0]:.4f},{rot[1]:.4f},{rot[2]:.4f},{rot[3]:.4f})")
    
    # Save skeleton JSON
    skel_json = {
        'name': name,
        'bone_count': bone_count,
        'bones': bone_data,
        'clip_count': len(skel['clip_names']),
        'clip_names': skel['clip_names'][:50],  # First 50
    }
    
    with open(os.path.join(OUTPUT_DIR, f"skeleton_{name}.json"), 'w') as f:
        json.dump(skel_json, f, indent=2)
    
    # =========================================================
    # 6) Parse clips from ANIZ
    # =========================================================
    print(f"\n  Clips ({len(skel['clip_names'])}):")
    
    aniz_off = skel['aniz_off']
    aniz_sz = skel['aniz_sz']
    
    clip_offs = []
    pos = aniz_off
    while True:
        i = data.find(b'anim', pos, aniz_off + aniz_sz)
        if i < 0:
            break
        clip_offs.append(i)
        pos = i + 4
    
    clips = []
    for co in clip_offs:
        cname = data[co+0x6C:co+0x6C+48].split(b'\x00')[0].decode('ascii', 'replace')
        if not cname:
            continue
        hdr = struct.unpack_from('<24I', data, co)
        bsz = hdr[7]
        trk_count = hdr[11]
        trk_off = hdr[13]
        timing_count = hdr[6]
        
        tracks = []
        for t in range(trk_count):
            t_off = co + trk_off + t * 24
            if t_off + 8 > co + bsz:
                break
            bone = struct.unpack_from('<H', data, t_off)[0]
            ch = struct.unpack_from('<H', data, t_off + 2)[0]
            val = struct.unpack_from('<I', data, t_off + 4)[0]
            tracks.append({'bone': bone, 'channel': ch, 'value': val})
        
        clips.append({
            'name': cname,
            'offset': co,
            'size': bsz,
            'track_count': trk_count,
            'timing_count': timing_count,
            'tracks': tracks,
        })
    
    # Print first 20 clips
    for clip in clips[:20]:
        trk_strs = []
        for t in clip['tracks']:
            if t['value'] == 0xFFFFFFFF:
                trk_strs.append(f"b{t['bone']}:ch{t['channel']}=NONE")
            elif t['channel'] == 8:
                f = struct.unpack('<f', struct.pack('<I', t['value']))[0]
                trk_strs.append(f"b{t['bone']}:ch8={f:.1f}")
            else:
                trk_strs.append(f"b{t['bone']}:ch{t['channel']}={t['value']}")
        print(f"    '{clip['name']}' size={clip['size']:5d} tracks={clip['track_count']:3d}: {' '.join(trk_strs)}")
    
    # Save clips JSON
    clips_json = []
    for clip in clips:
        clips_json.append({
            'name': clip['name'],
            'size': clip['size'],
            'track_count': clip['track_count'],
            'timing_count': clip['timing_count'],
            'tracks': clip['tracks'],
        })
    
    with open(os.path.join(OUTPUT_DIR, f"clips_{name}.json"), 'w') as f:
        json.dump(clips_json, f, indent=2)

# =========================================================
# 7) NM40 data dump (first skeleton with NM40)
# =========================================================
print(f"\n{'='*70}")
print("NM40 DATA ANALYSIS")
print(f"{'='*70}")

for skel in skeletons:
    if skel['nm40_off'] is None:
        continue
    
    nm40_off = skel['nm40_off']
    nm40_sz = skel['nm40_sz']
    name = skel['name']
    
    print(f"\n  {name} NM40 @0x{nm40_off:X} size=0x{nm40_sz:X}")
    
    # Header
    hdr = struct.unpack_from('<16I', data, nm40_off)
    data_off = hdr[10]  # +0x28
    data_sz = hdr[11]   # +0x2C
    print(f"    Data offset: 0x{data_off:X}, size: 0x{data_sz:X}")
    print(f"    +0x08: lo16={hdr[2]&0xFFFF} hi16={(hdr[2]>>16)&0xFFFF}")
    print(f"    +0x30: {hdr[12]} +0x34: {hdr[13]} +0x38: {hdr[14]} +0x3C: {hdr[15]}")
    
    # Find animated bone list (the byte sequence after +0x11C in NM40 header area)
    # Look for the pattern: sequential bytes that are valid bone indices
    # The bone list is at NM40+0x11C
    bone_list = []
    for i in range(skel['bone_count']):
        b = data[nm40_off + 0x11C + i]
        if b >= skel['bone_count']:
            break
        bone_list.append(b)
    
    print(f"    Animated bones: {bone_list} ({len(bone_list)} bones)")
    
    # Save NM40 data block raw dump
    abs_data_off = nm40_off + data_off
    nm40_data = data[abs_data_off:abs_data_off + min(data_sz, 0x10000)]
    with open(os.path.join(OUTPUT_DIR, f"nm40_data_{name}.bin"), 'wb') as f:
        f.write(nm40_data)
    print(f"    Saved first 0x{len(nm40_data):X} bytes of data block")

# =========================================================
# 8) Summary report
# =========================================================
print(f"\n{'='*70}")
print("SUMMARY")
print(f"{'='*70}")

report = {
    'wad_file': WAD,
    'total_resources': num_files,
    'skeletons': [],
}

for skel in skeletons:
    skel_report = {
        'name': skel['name'],
        'bone_count': skel['bone_count'],
        'clip_count': len(skel['clip_names']),
        'has_nm40': skel['nm40_off'] is not None,
        'nm40_data_size': skel['nm40_sz'] if skel['nm40_sz'] else 0,
    }
    report['skeletons'].append(skel_report)
    print(f"  {skel['name']}: {skel['bone_count']} bones, {len(skel['clip_names'])} clips, NM40={'yes' if skel['nm40_off'] else 'no'}")

with open(os.path.join(OUTPUT_DIR, 'report.json'), 'w') as f:
    json.dump(report, f, indent=2)

print(f"\nOutput files saved to: {OUTPUT_DIR}")
print("Done!")
