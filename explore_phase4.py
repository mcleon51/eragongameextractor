#!/usr/bin/env python3
"""Phase 4: ANIM track value decode + NM40 per-bone data mapping"""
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
# 1) Parse ALL clips in Eragon ANIZ with the 24-byte track format
# =========================================================
print("=" * 70)
print("ALL ERAGON CLIPS: track data with 24-byte records")
print("=" * 70)

eragon_aniz = 0x7D000
eragon_size = 0x17D38

# Find all anim blocks
clip_offs = []
pos = eragon_aniz
while True:
    i = data.find(b'anim', pos, eragon_aniz + eragon_size)
    if i < 0:
        break
    clip_offs.append(i)
    pos = i + 4

# Parse each clip
clips = []
for co in clip_offs:
    name = data[co+0x6C:co+0x6C+48].split(b'\x00')[0].decode('ascii', 'replace')
    if not name:
        continue
    hdr = struct.unpack_from('<24I', data, co)
    bsz = hdr[7]
    trk_count = hdr[11]
    trk_off_field = hdr[12]
    
    # Parse tracks using 24-byte format
    tracks = []
    for t in range(trk_count):
        t_off = co + 0xB0 + t * 24
        if t_off + 8 > co + bsz:
            break
        bone = struct.unpack_from('<H', data, t_off)[0]
        ch = struct.unpack_from('<H', data, t_off + 2)[0]
        val = struct.unpack_from('<I', data, t_off + 4)[0]
        tracks.append((bone, ch, val))
    
    clips.append((name, co, bsz, trk_count, tracks))

# Print summary for all clips
print(f"Found {len(clips)} clips in Eragon ANIZ\n")

# Print first 30 clips
for name, co, bsz, trk_count, tracks in clips[:30]:
    val_strs = []
    for bone, ch, val in tracks:
        if val == 0xFFFFFFFF:
            val_strs.append(f"b{bone}:ch{ch}=NONE")
        else:
            val_strs.append(f"b{bone}:ch{ch}={val}")
    print(f"  '{name}' size={bsz:5d} tracks={trk_count:3d}: {' '.join(val_strs)}")

# =========================================================
# 2) Find clips with ch=8 tracks (direct float values)
# =========================================================
print("\n" + "=" * 70)
print("CLIPS WITH ch=8 TRACKS (look for float values)")
print("=" * 70)

for name, co, bsz, trk_count, tracks in clips:
    ch8_tracks = [(b, c, v) for b, c, v in tracks if c == 8]
    if ch8_tracks:
        print(f"\n  '{name}' (size={bsz}):")
        for bone, ch, val in ch8_tracks:
            f = struct.unpack_from('<I', data, 0)[0]  # placeholder
            f = struct.unpack('<f', struct.pack('<I', val))[0]
            print(f"    bone={bone:3d} ch=8 val=0x{val:08X} ({val:12d}) float={f:.6f}")

# =========================================================
# 3) NM40 +0x3000 data: read as bone parent pairs and check
# =========================================================
print("\n" + "=" * 70)
print("NM40 @0x5000: +0x3000 DATA AS BONE PAIRS")
print("=" * 70)

nm40 = 0x5000
nm40_data = nm40 + 0x3000  # 0x8000

# Read 86 bone pairs (or whatever fits)
print("First 50 u16 pairs:")
for i in range(50):
    a, b = struct.unpack_from('<HH', data, nm40_data + i * 4)
    print(f"  [{i:3d}] ({a:4d}, {b:4d})")

# =========================================================
# 4) NM40 data: search for per-bone track structures
#    Theory: NM40 stores one track per animated bone, 
#    with keyframe data at known offsets
# =========================================================
print("\n" + "=" * 70)
print("NM40 DATA: SEARCH FOR PER-BONE TRACK HEADERS")
print("=" * 70)

# The +0x11C bone list has 26 bones.
# Let's see if there are 26 track-like structures at +0x3000
# Each track might have a header followed by keyframe data

# Check if the data at +0x3000 has a repeating pattern with stride
# that matches 26 or 86 entries
print("Scanning for repeating patterns in NM40 data...")

# Method: look for the same u16 value at regular intervals
for stride in [4, 8, 10, 14, 16, 20, 24, 28, 32, 36, 40, 44, 48]:
    # Check if the first u16 repeats at this stride
    base = struct.unpack_from('<H', data, nm40_data)[0]
    matches = 0
    for i in range(1, 100):
        v = struct.unpack_from('<H', data, nm40_data + i * stride)[0]
        if v == base:
            matches += 1
    if matches > 5:
        print(f"  stride={stride}: {matches} matches for first u16={base}")

# =========================================================
# 5) NM40: try to find the keyframe count per bone
#    If there are 26 animated bones, and the data block is
#    0x75000 - 0x3000 = 0x72000 = 466944 bytes
#    per bone: 466944 / 26 = 17959 bytes
#    per bone: 466944 / 86 = 5429 bytes
# =========================================================
print("\n" + "=" * 70)
print("NM40 DATA SIZE ANALYSIS")
print("=" * 70)

data_size = 0x75000 - 0x3000
print(f"Data block size: 0x{data_size:X} ({data_size} bytes)")
print(f"  Per 26 bones: {data_size // 26} bytes")
print(f"  Per 86 bones: {data_size // 86} bytes")
print(f"  Per 1740 (header val): {data_size // 1740} bytes")
print(f"  Per 204 (header val): {data_size // 204} bytes")

# =========================================================
# 6) NM40 header analysis: +0x08 packed value
# =========================================================
print("\n" + "=" * 70)
print("NM40 HEADER @0x5000: ALL FIELDS")
print("=" * 70)

hdr = struct.unpack_from('<16I', data, nm40)
for i in range(16):
    v = hdr[i]
    lo16 = v & 0xFFFF
    hi16 = (v >> 16) & 0xFFFF
    f = struct.unpack_from('<f', data, nm40 + i*4)[0]
    f_ok = -100 < f < 100 and not math.isnan(f)
    print(f"  +0x{i*4:02X}: 0x{v:08X} ({v:12d}) lo16={lo16:6d} hi16={hi16:6d}" + (f" float={f:.6f}" if f_ok else ""))

# =========================================================
# 7) NM40: try offset = val * 8 (stride through bone pair table)
# =========================================================
print("\n" + "=" * 70)
print("NM40: ANIM val AS INDEX INTO +0x3000 TABLE")
print("=" * 70)

# For each unique track value, show what bone pairs surround it
nm40 = 0x5000
unique_vals = set()
for name, co, bsz, trk_count, tracks in clips:
    for bone, ch, val in tracks:
        if val != 0xFFFFFFFF and val < 10000:
            unique_vals.add((bone, ch, val))

for bone, ch, val in sorted(unique_vals)[:20]:
    # Show surrounding data at +0x3000 + val * 4 (u32 indexed)
    abs_u32 = nm40 + 0x3000 + val * 4
    abs_u16 = nm40 + 0x3000 + val * 2
    abs_byte = nm40 + 0x3000 + val
    
    # Show as u16 pairs (bone relationships)
    if abs_u16 + 8 <= len(data):
        p = struct.unpack_from('<4H', data, abs_u16)
        print(f"  bone={bone:2d} ch={ch} val={val:5d} -> NM40+0x3000+{val}*2: u16={list(p)}")
    
    # Also show as byte
    if abs_byte + 8 <= len(data):
        b = list(data[abs_byte:abs_byte+8])
        print(f"    -> byte: {b}")

# =========================================================
# 8) NM40: try offset = val * 14 (stride through 7-int16 frames)
# =========================================================
print("\n" + "=" * 70)
print("NM40: ANIM val AS INDEX * 14 INTO DATA")
print("=" * 70)

for bone, ch, val in sorted(unique_vals)[:10]:
    abs_off = nm40 + 0x3000 + val * 14
    if abs_off + 28 <= len(data):
        vals = struct.unpack_from('<7h', data, abs_off)
        fvals = [v / 1000.0 for v in vals[:3]]
        qvals = [v / 32767.0 for v in vals[3:7]]
        qnorm = math.sqrt(sum(v*v for v in qvals))
        print(f"  bone={bone:2d} ch={ch} val={val:5d} -> int16={[v for v in vals]} pos={[round(f,4) for f in fvals]} quat_norm={qnorm:.4f}")

# =========================================================
# 9) NM40: look at the +0x40 to +0xB8 region
# =========================================================
print("\n" + "=" * 70)
print("NM40 +0x40 TO +0xB8 REGION")
print("=" * 70)

for i in range(0x40, 0xB8, 4):
    v = struct.unpack_from('<I', data, nm40 + i)[0]
    lo16 = v & 0xFFFF
    hi16 = (v >> 16) & 0xFFFF
    f = struct.unpack_from('<f', data, nm40 + i)[0]
    f_ok = -10 < f < 10 and not math.isnan(f) and f != 0
    tag = f" float={f:.4f}" if f_ok else ""
    if v != 0:
        print(f"  +0x{i:03X}: 0x{v:08X} ({v:10d}) lo16={lo16:6d} hi16={hi16:6d}{tag}")

# =========================================================
# 10) NM40: +0x160 to +0x3000 has sequential bytes
# =========================================================
print("\n" + "=" * 70)
print("NM40 +0x160 REGION (sequential byte pattern)")
print("=" * 70)

for i in range(0x160, 0x180, 4):
    v = struct.unpack_from('<I', data, nm40 + i)[0]
    print(f"  +0x{i:03X}: 0x{v:08X}")

# =========================================================
# 11) Try to match ANIM clip header +0x14/+0x18 to NM40 values
# =========================================================
print("\n" + "=" * 70)
print("CLIP HEADER VALUES vs NM40")
print("=" * 70)

# Check header +0x14 and +0x18 values
nm40_vals = {
    'packed_08': struct.unpack_from('<I', data, nm40 + 0x08)[0],
    'val_30': struct.unpack_from('<I', data, nm40 + 0x30)[0],
    'val_34': struct.unpack_from('<I', data, nm40 + 0x34)[0],
    'val_38': struct.unpack_from('<I', data, nm40 + 0x38)[0],
    'val_3C': struct.unpack_from('<I', data, nm40 + 0x3C)[0],
}
print(f"NM40 header values: {nm40_vals}")

# Check first few clips
for name, co, bsz, trk_count, tracks in clips[:5]:
    hdr = struct.unpack_from('<24I', data, co)
    print(f"  '{name}': +0x14={hdr[5]} +0x18={hdr[6]} +0x1C=0x{hdr[7]:X} +0x20={hdr[8]} +0x24=0x{hdr[9]:X} +0x2C={hdr[11]} +0x30=0x{hdr[12]:X}")

# =========================================================
# 12) Deep dive: NM40 data at the ANIM track value offsets
#     Let's check if value 0, 3, 121 etc. point to meaningful data
# =========================================================
print("\n" + "=" * 70)
print("NM40 DATA AT TRACK VALUE OFFSETS (byte addressing)")
print("=" * 70)

# Theory: value is a byte offset from +0x3000
# But value=121 -> only 121 bytes into the data? That seems too small.
# Theory: value is a u32 offset (value*4) into data
# value=121*4 = 484 bytes into data
# Theory: value is a u16 offset (value*2) into data
# value=121*2 = 242 bytes into data

for val in [0, 3, 121, 128, 226, 230, 232]:
    print(f"\n  val={val}:")
    # Try byte offset
    off_b = nm40 + 0x3000 + val
    if off_b + 16 <= len(data):
        u16s = struct.unpack_from('<8H', data, off_b)
        print(f"    byte+{val:5d}: u16={list(u16s)}")
    
    # Try *2 offset
    off_2 = nm40 + 0x3000 + val * 2
    if off_2 + 16 <= len(data):
        u16s = struct.unpack_from('<8H', data, off_2)
        print(f"    *2+{val*2:5d}: u16={list(u16s)}")
    
    # Try *4 offset
    off_4 = nm40 + 0x3000 + val * 4
    if off_4 + 16 <= len(data):
        u16s = struct.unpack_from('<8H', data, off_4)
        u32s = struct.unpack_from('<4I', data, off_4)
        print(f"    *4+{val*4:5d}: u16={list(u16s)} u32={[f'0x{v:X}' for v in u32s]}")

# =========================================================
# 13) ARPC: parse the sub-block table
# =========================================================
print("\n" + "=" * 70)
print("ARPC SUB-BLOCK TABLE")
print("=" * 70)

arpc_off = 0xE2F000
arpc_sz = 0x9C000

# Header: +0x00='arpc', +0x04=18, +0x08=size, +0x0C=138 (sub-block count?)
# +0x10=90364, +0x14=1, +0x18=622592, +0x1C=32
# Then pairs of (u32 id, u32 offset) starting at +0x20
n_subs = struct.unpack_from('<I', data, arpc_off + 0x0C)[0]
print(f"  Sub-block count: {n_subs}")
print(f"  Header:")
for i in range(8):
    v = struct.unpack_from('<I', data, arpc_off + i*4)[0]
    print(f"    +0x{i*4:02X}: {v} (0x{v:X})")

# Parse sub-block table
print(f"\n  Sub-block table (id, offset):")
for i in range(min(n_subs, 30)):
    off_in_table = arpc_off + 0x20 + i * 8
    sub_id = struct.unpack_from('<I', data, off_in_table)[0]
    sub_off = struct.unpack_from('<I', data, off_in_table + 4)[0]
    # What's at the sub-block?
    abs_off = arpc_off + sub_off
    if abs_off + 16 <= arpc_off + arpc_sz:
        magic = data[abs_off:abs_off+4]
        sub_sz = struct.unpack_from('<I', data, abs_off + 4)[0]
        print(f"    [{i:3d}] id={sub_id:4d} offset=0x{sub_off:06X} ({sub_off:8d}) -> magic={magic!r} size=0x{sub_sz:X}")
    else:
        print(f"    [{i:3d}] id={sub_id:4d} offset=0x{sub_off:06X} ({sub_off:8d}) -> OUT OF RANGE")
