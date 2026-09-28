#!/usr/bin/env python3
"""Verify bind matrices, search for mesh vertex data, check boot.wad"""
import struct, sys, os, math

WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
BOOT_WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\wad\boot.wad"
SHELL_WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\wad\shell.wad"

def load_wad(path):
    with open(path, "rb") as f:
        return f.read()

data = load_wad(WAD)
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
# 1) Verify bind matrices: M1 local, M2 = M1^-1, M3 = rotation-only
# =========================================================
print("=" * 70)
print("BIND MATRIX VERIFICATION (Eragon, 86 bones)")
print("=" * 70)

aniz_off = 0x7D000
hier_off = aniz_off + 0x40
h_ver, h_bone_count, h_bind_off, h_parent_off, h_skel_off, h_tail = \
    struct.unpack_from('<6I', data, hier_off + 4)
bind_base = hier_off + h_bind_off
parents = list(data[hier_off + h_parent_off : hier_off + h_parent_off + h_bone_count])

def mat4_from_row_major(f16):
    """Read 4x4 from row-major float layout (DirectX convention)"""
    return [list(f16[i*4:(i+1)*4]) for i in range(4)]

def mat4_mul(A, B):
    """4x4 matrix multiply"""
    C = [[0]*4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            for k in range(4):
                C[i][j] += A[i][k] * B[k][j]
    return C

def mat4_invert(M):
    """4x4 matrix inverse (Gauss-Jordan)"""
    import copy
    a = copy.deepcopy(M)
    inv = [[1.0 if i==j else 0.0 for j in range(4)] for i in range(4)]
    for col in range(4):
        max_row = col
        for row in range(col+1, 4):
            if abs(a[row][col]) > abs(a[max_row][col]):
                max_row = row
        a[col], a[max_row] = a[max_row], a[col]
        inv[col], inv[max_row] = inv[max_row], inv[col]
        pivot = a[col][col]
        if abs(pivot) < 1e-10:
            return None
        for j in range(4):
            a[col][j] /= pivot
            inv[col][j] /= pivot
        for row in range(4):
            if row == col:
                continue
            factor = a[row][col]
            for j in range(4):
                a[row][j] -= factor * a[col][j]
                inv[row][j] -= factor * inv[col][j]
    return inv

def mat_det3(R):
    """Determinant of 3x3 rotation part"""
    return (R[0][0]*(R[1][1]*R[2][2]-R[1][2]*R[2][1])
           -R[0][1]*(R[1][0]*R[2][2]-R[1][2]*R[2][0])
           +R[0][2]*(R[1][0]*R[2][1]-R[1][1]*R[2][0]))

def mat3_transpose(R):
    return [[R[j][i] for j in range(3)] for i in range(3)]

# Check several bones
for bone in [0, 1, 2, 4, 10, 42]:
    if bone >= h_bone_count:
        continue
    base = bind_base + bone * 192
    m1_flat = struct.unpack_from('<16f', data, base)
    m2_flat = struct.unpack_from('<16f', data, base + 64)
    m3_flat = struct.unpack_from('<16f', data, base + 128)
    
    M1 = mat4_from_row_major(m1_flat)
    M2 = mat4_from_row_major(m2_flat)
    M3 = mat4_from_row_major(m3_flat)
    
    # Check M2 = M1^-1
    M1_inv = mat4_invert(M1)
    if M1_inv:
        diff = sum(abs(M2[i][j] - M1_inv[i][j]) for i in range(4) for j in range(4))
        m2_is_inv = diff < 0.001
    else:
        m2_is_inv = False
        diff = 999
    
    # Check M3 = rotation only (M1 with translation zeroed)
    m3_is_rot_only = all(abs(M3[i][j] - M1[i][j]) < 0.001 for i in range(3) for j in range(4))
    m3_has_no_trans = all(abs(M3[3][j]) < 0.001 for j in range(3))
    m3_last_row_ok = abs(M3[3][3] - 1.0) < 0.001
    
    # Check rotation orthogonality
    R = [row[:3] for row in M1[:3]]
    det = mat_det3(R)
    rt_r = mat3_transpose(R)
    ortho_err = sum(abs(sum(R[i][k]*rt_r[k][j] for k in range(3)) - (1.0 if i==j else 0.0)) for i in range(3) for j in range(3))
    
    p = parents[bone]
    actual_parent = p - 1 if p > 0 else -1
    
    print(f"\nBone {bone:3d} (parent={actual_parent:3d}):")
    print(f"  M2 = M1^-1? {m2_is_inv} (err={diff:.6f})")
    print(f"  M3 = rot-only? {m3_is_rot_only and m3_has_no_trans and m3_last_row_ok}")
    print(f"  M1 rotation ortho error: {ortho_err:.6f}, det={det:.4f}")
    print(f"  M1 translation: ({M1[3][0]:.4f}, {M1[3][1]:.4f}, {M1[3][2]:.4f})")

# =========================================================
# 2) Urgal bind matrices - verify same format
# =========================================================
print("\n" + "=" * 70)
print("BIND MATRIX VERIFICATION (Urgal, 59 bones)")
print("=" * 70)

urgal_aniz = 0x93D000
urgal_hier = urgal_aniz + 0x40
u_ver, u_bone_count, u_bind_off, u_parent_off, u_skel_off, u_tail = \
    struct.unpack_from('<6I', data, urgal_hier + 4)
u_bind_base = urgal_hier + u_bind_off
u_parents = list(data[urgal_hier + u_parent_off : urgal_hier + u_parent_off + u_bone_count])

for bone in [0, 1, 2, 5]:
    if bone >= u_bone_count:
        continue
    base = u_bind_base + bone * 192
    m1_flat = struct.unpack_from('<16f', data, base)
    m2_flat = struct.unpack_from('<16f', data, base + 64)
    
    M1 = mat4_from_row_major(m1_flat)
    M2 = mat4_from_row_major(m2_flat)
    M1_inv = mat4_invert(M1)
    
    diff = sum(abs(M2[i][j] - M1_inv[i][j]) for i in range(4) for j in range(4)) if M1_inv else 999
    
    p = u_parents[bone]
    actual_parent = p - 1 if p > 0 else -1
    print(f"Bone {bone:3d} (parent={actual_parent:3d}): M2=M1^-1? err={diff:.6f}  trans=({M1[3][0]:.4f},{M1[3][1]:.4f},{M1[3][2]:.4f})")

# =========================================================
# 3) NM40: Scan for vertex-like float data (positions in [-10, 50] range)
# =========================================================
print("\n" + "=" * 70)
print("SEARCHING FOR VERTEX DATA IN NM40 (Eragon)")
print("=" * 70)

nm40_off = 0x5000
nm40_sz = 0x78000
nm40_end = nm40_off + nm40_sz

# Scan for runs of 3 consecutive floats that look like vertex positions
# Character vertices are typically in range [-50, 50]
vertex_runs = []
i = 0
run_start = None
while nm40_off + i + 12 <= nm40_end:
    x, y, z = struct.unpack_from('<3f', data, nm40_off + i)
    is_vertex = (-50 < x < 50 and -50 < y < 50 and -50 < z < 50 and
                 (abs(x) + abs(y) + abs(z)) > 0.001 and
                 not (math.isnan(x) or math.isnan(y) or math.isnan(z)))
    if is_vertex:
        if run_start is None:
            run_start = i
    else:
        if run_start is not None:
            run_len = i - run_start
            if run_len >= 36:  # at least 12 vertices
                vertex_runs.append((run_start, run_len))
            run_start = None
    i += 4
if run_start is not None:
    run_len = i - run_start
    if run_len >= 36:
        vertex_runs.append((run_start, run_len))

print(f"Found {len(vertex_runs)} potential vertex runs:")
for start, length in vertex_runs[:10]:
    nverts = length // 12
    print(f"  +0x{start:05X} length={length} bytes ({nverts} vertices)")
    # Show first 5 vertices
    for v in range(min(5, nverts)):
        x, y, z = struct.unpack_from('<3f', data, nm40_off + start + v * 12)
        print(f"    [{v:4d}] ({x:8.4f}, {y:8.4f}, {z:8.4f})")

# =========================================================
# 4) Scan the ENTIRE WAD for vertex-like float triplets
# =========================================================
print("\n" + "=" * 70)
print("SEARCHING FOR VERTEX DATA IN ENTIRE WAD")
print("=" * 70)

# Focus on regions NOT in NM40/ANIZ/ADAT blocks
# Look for large contiguous regions of float data
wad_end = len(data)
vertex_runs_all = []
i = 0
run_start = None
# Skip known large blocks
skip_regions = [(0x5000, 0x7D000), (0x3FF000, 0x4F7000), (0x6E5000, 0x7E1000),
                (0x921000, 0x95E000), (0xA7C000, 0xAAE000), (0xBB9000, 0xBF5000),
                (0xCF8000, 0xD25000)]

def in_skip_region(off):
    for s, e in skip_regions:
        if s <= off < e:
            return True
    return False

while i + 12 <= wad_end:
    x, y, z = struct.unpack_from('<3f', data, i)
    is_vertex = (-100 < x < 100 and -100 < y < 100 and -100 < z < 100 and
                 (abs(x) + abs(y) + abs(z)) > 0.01 and
                 not (math.isnan(x) or math.isnan(y) or math.isnan(z)))
    if is_vertex and not in_skip_region(i):
        if run_start is None:
            run_start = i
    else:
        if run_start is not None:
            run_len = i - run_start
            if run_len >= 108:  # at least 36 vertices
                vertex_runs_all.append((run_start, run_len))
            run_start = None
    i += 4
if run_start is not None:
    run_len = i - run_start
    if run_len >= 108:
        vertex_runs_all.append((run_start, run_len))

print(f"Found {len(vertex_runs_all)} potential vertex runs outside NM40/ANIZ:")
for start, length in sorted(vertex_runs_all, key=lambda x: -x[1])[:15]:
    nverts = length // 12
    # Check what's at this offset
    m = data[start:start+4]
    nearby_type = ""
    # Find the nearest resource record
    for idx, lo in recs:
        tf, sz, roff, pad = lib_recs[idx]
        if roff <= start < roff + sz:
            nearby_type = f"in resource @0x{roff:X} size=0x{sz:X}"
            break
    print(f"  0x{start:06X} length={length:6d} ({nverts:5d} verts) magic={m!r:20s} {nearby_type}")

# =========================================================
# 5) Check BRXB blocks for mesh data
# =========================================================
print("\n" + "=" * 70)
print("BRXB BLOCK DEEP ANALYSIS")
print("=" * 70)

brxb_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] in (b'brxb', b'BRXB'):
        brxb_recs.append((off, sz, idx))

for off, sz in brxb_recs[:5]:
    print(f"\n  BRXB @0x{off:X} size=0x{sz:X} ({sz} bytes)")
    # Read header
    hdr = struct.unpack_from('<4I', data, off)
    nsub = hdr[1]  # +0x04
    total = hdr[2]  # +0x08
    hdr_size = hdr[3]  # +0x0C
    print(f"    +0x04 (nsub?)={nsub}  +0x08 (total?)={total}  +0x0C (hdr_size?)={hdr_size}")
    
    # Dump the sub-block headers
    pos = hdr_size
    sub_count = 0
    while pos + 8 <= sz and sub_count < 10:
        magic = data[off+pos:off+pos+4]
        if magic == b'\x00' * 4:
            break
        sub_sz = struct.unpack_from('<I', data, off+pos+4)[0]
        print(f"    sub @+0x{pos:04X}: magic={magic!r} size=0x{sub_sz:X} ({sub_sz})")
        
        # If this sub-block has float data, dump it
        if sub_sz > 16 and sub_sz < sz - pos:
            floats = struct.unpack_from(f'<{min(sub_sz//4, 12)}f', data, off+pos+8)
            in_range = all(-100 < f < 100 and not math.isnan(f) for f in floats)
            if in_range:
                print(f"      floats: {[f'{f:.4f}' for f in floats[:12]]}")
        
        pos += sub_sz
        sub_count += 1

# =========================================================
# 6) Check BSH offsets - what's at those file offsets?
# =========================================================
print("\n" + "=" * 70)
print("BSH REFERENCE TARGETS")
print("=" * 70)

bsh_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'BSH\x00':
        bsh_recs.append((off, sz, idx))

for off, sz in bsh_recs:
    ref_off = struct.unpack_from('<I', data, off + 0x18)[0]
    label = data[off+0x0C:off+0x14].split(b'\x00')[0].decode('ascii', 'replace')
    sub = data[off+8:off+12]
    print(f"\n  BSH @0x{off:X} label='{label}' sub={sub!r} -> 0x{ref_off:X}")
    if ref_off < len(data):
        # Check if it looks like float data
        vals = struct.unpack_from('<16f', data, ref_off)
        in_range = all(-200 < f < 200 and not math.isnan(f) for f in vals)
        # Also check what's before the reference
        before = data[ref_off-8:ref_off] if ref_off >= 8 else b''
        print(f"    Data at 0x{ref_off:X}: first 16 floats in range={in_range}")
        if in_range:
            print(f"    {[f'{f:.4f}' for f in vals[:8]]}")
        # Check the magic at this offset
        m = data[ref_off:ref_off+4]
        print(f"    Magic at target: {m!r}")

# =========================================================
# 7) Check DBDB blocks more carefully
# =========================================================
print("\n" + "=" * 70)
print("DBDB BLOCK STRUCTURE")
print("=" * 70)

dbdb_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'DBDB':
        dbdb_recs.append((off, sz, idx))

for off, sz in dbdb_recs[:3]:
    print(f"\n  DBDB @0x{off:X} size=0x{sz:X}")
    # Header
    magic, ver, payload_sz = struct.unpack_from('<3I', data, off)
    print(f"    magic={magic:08X} ver={ver} payload_sz={payload_sz}")
    
    # After the 12-byte header, there seem to be sub-records
    pos = 12
    while pos + 8 <= sz:
        # Try to read as a sub-record
        w0, w1 = struct.unpack_from('<2I', data, off + pos)
        # Check if w0 looks like a size and w1 looks like a count
        if 0 < w0 < sz and 0 < w1 < 1000:
            print(f"    @+0x{pos:04X}: size=0x{w0:X} ({w0}) count={w1}")
        pos += 8
        if pos > 100:
            break
