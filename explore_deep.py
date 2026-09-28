#!/usr/bin/env python3
"""Deep exploration of NM40 internals, ANIM clip data, BSH, DBDB"""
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

def hexdump(data, offset, length, prefix="  "):
    """Print hex dump of bytes"""
    for i in range(0, length, 16):
        chunk = data[offset+i:offset+i+16]
        hex_str = ' '.join(f'{b:02X}' for b in chunk)
        ascii_str = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        print(f"{prefix}0x{offset+i:05X}: {hex_str:<48s} {ascii_str}")

def try_read_clip_at(wad, clip_off):
    """Try to read keyframe data from an ANIM clip"""
    hdr = struct.unpack_from('<16I', data, clip_off)
    magic = data[clip_off:clip_off+4]
    if magic != b'anim':
        return None
    ver = hdr[1]
    duration = hdr[2]
    nc = hdr[4]
    bsz = hdr[7]
    trk_cnt = hdr[11]
    name_off = clip_off + 0x6C
    name = data[name_off:name_off+48].split(b'\x00')[0].decode('ascii', 'replace')
    
    result = {
        'name': name, 'duration': duration, 'num_channels': nc,
        'block_size': bsz, 'track_count': trk_cnt, 'offset': clip_off
    }
    
    # Read track records
    tracks = []
    track_start_off = struct.unpack_from('<I', data, clip_off + 0x30)[0]
    if track_start_off == 0 or track_start_off >= bsz:
        track_start_off = 0xB0
    
    pos = track_start_off
    for t in range(trk_cnt):
        if pos + 8 <= bsz:
            v = struct.unpack_from('<I', data, clip_off + pos)[0]
            val = struct.unpack_from('<I', data, clip_off + pos + 4)[0]
            bone = v & 0xFFFF
            ch = (v >> 16) & 0xFFFF
            tracks.append({'bone': bone, 'channel': ch, 'value': val, 'offset': pos})
        pos += 8
    
    result['tracks'] = tracks
    
    # Look for any data after the tracks
    data_after_tracks = bsz - pos
    if data_after_tracks > 0:
        result['data_after_tracks'] = data_after_tracks
        result['data_after_tracks_offset'] = pos
        # Try to read as floats
        nfloats = min(data_after_tracks // 4, 20)
        floats = struct.unpack_from(f'<{nfloats}f', data, clip_off + pos)
        result['tail_floats'] = floats
    
    return result

# =========================================================
# 1) Read several ANIM clips and examine their data after tracks
# =========================================================
print("=" * 70)
print("ANIM CLIP DATA AFTER TRACK RECORDS")
print("=" * 70)

# Find all clips in Eragon bank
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

print(f"Found {len(clip_offs)} clips in Eragon ANIZ")

# Examine several clips
for clip_off in clip_offs[:8]:
    r = try_read_clip_at(data, clip_off)
    if r:
        print(f"\n  Clip '{r['name']}' @0x{r['offset']:X}")
        print(f"    duration={r['duration']} nc={r['num_channels']} bsz={r['block_size']} trk={r['track_count']}")
        for t in r['tracks']:
            print(f"    track: bone={t['bone']:3d} ch={t['channel']} val=0x{t['value']:08X} ({t['value']}) @+0x{t['offset']:X}")
        if 'tail_floats' in r:
            print(f"    tail data: {r['data_after_tracks']} bytes after tracks, {len(r['tail_floats'])} floats:")
            print(f"      {r['tail_floats'][:12]}")

# =========================================================
# 2) NM40 internal structure - look at the region between header and data
# =========================================================
print("\n" + "=" * 70)
print("NM40 INTERNAL STRUCTURE (Eragon)")
print("=" * 70)

nm40 = 0x5000
nm40_sz = 0x78000

# The header is 0x40 bytes, but let's look at what follows
# +0x40 has (3,3,0,0x50,0,...,0x20200000,...)
# Let's check if +0x40 is a sub-header for a table

# +0x34=204, +0x38=1740, +0x3C=184
# 204 * 184 = 37536. 0x3000 - 0x40 = 0x2FC0 = 12224. 37536 > 12224, so that doesn't work
# 204 + 1740 = 1944. No.
# Maybe +0x34 is a count and +0x38 is another count
# Or +0x38 is the total keyframe data offset

# Let's look at what's at offset +0x38 from NM40 start
print(f"\nAt NM40+0x38: {struct.unpack_from('<I', data, nm40+0x38)[0]} (0x{struct.unpack_from('<I', data, nm40+0x38)[0]:X})")
print(f"This equals {struct.unpack_from('<I', data, nm40+0x38)[0]} which for Eragon = 1740")
print(f"There are 220 clips. 1740/220 = {1740/220:.2f}")

# Hmm let me check: 0xCC = 204, 0x6CC = 1740, 0xB8 = 184
# 204 bytes from +0x40 would be a table of 204/4 = 51 u32s or 204/8 = 25.5 u64s
# Could be 204 = offset to something? Or count?
# Let's check if there's a table at +0x34 offset:
# +0x34 says 204, maybe that's number of keyframe entries
# 204 * 8 = 1632 bytes. +0xB8 + 1632 = 0xB8 + 0x660 = 0x718. Close to 0x6CC=1740!

# Wait: 0x6CC = 1740. If each entry is 8 bytes: 1740/8 = 217.5 entries
# If each entry is 4 bytes: 1740/4 = 435 entries
# If each entry is 204 bytes (stride): 1740/204 = 8.5

# Let me try: maybe +0x34 is stride, +0x38 is total number of entries, and +0x3C is something else
# Or: +0x34 = 204 could be related to bone count * something

# Actually let me look at the raw data at various interesting offsets
print("\n--- Region NM40+0xB8 to +0x200 (possible clip table?) ---")
# The +0x3C = 184 might be the number of bytes per clip descriptor in this table
# But 0xB8 + 184 * N should reach 0x3000... let's check
# 0x3000 - 0xB8 = 0x2F48 = 12104
# 12104 / 184 = 65.8... not clean
# 12104 / 8 = 1513 u32s
# Hmm

# Let's try: the table starts at 0xB8 and each entry is 8 bytes
# 0x3000 - 0xB8 = 0x2F48 = 12104 bytes / 8 = 1513 entries
# 1513 is close to... nothing specific

# What about looking at the +0x40 region as a different kind of structure?
# +0x40 = (3,3,0,0x50) then zeros then some flags
# Maybe this is a sub-block header for a "clip index" section

# Let me look at the data region at +0xB8 more carefully
# Remember: +0xB8 had pairs like (1,1), then u32 offsets
print("\n--- Detailed +0xB8 region ---")
for i in range(40):
    off = 0xB8 + i*4
    v = struct.unpack_from('<I', data, nm40 + off)[0]
    lo = v & 0xFFFF
    hi = (v >> 16) & 0xFFFF
    print(f"  +0x{off:03X}: 0x{v:08X} u16s=({lo},{hi})")

# =========================================================
# 3) Let's look at the actual anim track data values more carefully
# =========================================================
print("\n" + "=" * 70)
print("ANALYZING ANIM TRACK VALUES vs NM40 STRUCTURE")
print("=" * 70)

# The track records in ANIM clips have value fields.
# value=0xFFFFFFFF = chain end
# value=0 = default/zero
# value=0xE8 (232) = size of the ReadySword clip?
# value=3 = ?
# value=128 (0x80) = ?
# These values could be offsets into the NM40 keyframe data

# Let's check: for EragonGetHitForwardSmall with track value=128 (0x80)
# Is there keyframe data at NM40+0x80?
print("\nData at NM40+0x80:")
for i in range(8):
    v = struct.unpack_from('<I', data, nm40 + 0x80 + i*4)[0]
    fv = struct.unpack_from('<f', data, nm40 + 0x80 + i*4)[0]
    print(f"  +0x{0x80+i*4:03X}: 0x{v:08X} ({v}) float={fv:.4f}")

# Let's look at the pattern of track values across clips
print("\nTrack values across first 20 clips:")
for clip_off in clip_offs[:20]:
    r = try_read_clip_at(data, clip_off)
    if r:
        vals = [t['value'] for t in r['tracks'] if t['value'] != 0xFFFFFFFF]
        print(f"  {r['name']:40s} vals={[hex(v) for v in vals]}")

# =========================================================
# 4) Let's look at the actual data bytes in the NM40 data region
#    The main data region is at +0x28 = 0x3000
#    Try interpreting as int16 quaternions with float scale
# =========================================================
print("\n" + "=" * 70)
print("NM40 DATA REGION - TRYING INT16 QUATERNION DECODING")
print("=" * 70)

# 4 floats at +0x0C are all 1.0 and float at +0x1C is 3.0
# Maybe these are scale factors for quantized int16 data
# If stored as int16: value / 32767 * scale = float
# With scale=1.0 for xyz and scale=3.0 for w? That would be unusual

# Let's try: raw int16 values divided by 32767
data_start = 0x3000
data_size = 0x75000
print(f"Data region: NM40+0x{data_start:X} to +0x{data_start+data_size:X} ({data_size} bytes)")
print(f"  = {data_size//2} int16 values")
print(f"  = {data_size//4} int32/float32 values")

# Try reading as int16s at the very start of data region
print("\nFirst 40 int16 values:")
for i in range(40):
    v = struct.unpack_from('<h', data, nm40 + data_start + i*2)[0]
    fv = v / 32767.0
    print(f"  [{i:3d}] int16={v:6d}  scaled={fv:10.6f}")

# Try reading as int16 pairs (bone_idx, keyframe_idx)
print("\nFirst 20 u16 pairs:")
for i in range(20):
    a, b = struct.unpack_from('<HH', data, nm40 + data_start + i*4)
    print(f"  [{i:3d}] ({a:5d}, {b:5d})")

# =========================================================
# 5) Search for DBDB blocks
# =========================================================
print("\n" + "=" * 70)
print("DBDB BLOCKS")
print("=" * 70)

dbdb_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'DBDB':
        dbdb_recs.append((off, sz, idx))

for off, sz, idx in dbdb_recs[:5]:
    print(f"\n  DBDB @0x{off:X} size=0x{sz:X} ({sz} bytes)")
    hexdump(data, off, min(128, sz))

# =========================================================
# 6) Search for vertex data (float triplets in plausible range)
# =========================================================
print("\n" + "=" * 70)
print("SEARCHING FOR VERTEX DATA IN WAD")
print("=" * 70)

# Characters are likely within a few meters, so vertices should be in range [-10, 10]
# Search for runs of 3 consecutive floats in that range
# Focus on regions between known blocks

# First, let's look at BSH blocks more carefully
bsh_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'BSH\x00':
        bsh_recs.append((off, sz, idx))

print(f"Found {len(bsh_recs)} BSH blocks")
for off, sz, idx in bsh_recs:
    # The BSH blocks are tiny (28 bytes) - they seem to be headers/pointers
    # Let's decode them as potential mesh references
    h = struct.unpack_from('<7I', data, off)
    # +0x00 = BSH magic
    # +0x04 = version?
    # +0x08 = could be another magic? "B2C2" or "B2C1" or "B2C0"
    sub_magic = data[off+8:off+12]
    # +0x0C = might be a name/label
    label_bytes = data[off+0x0C:off+0x14]
    # +0x10 = seems like a u32
    # +0x18 = u32 - could be offset or size
    v18 = h[6]
    print(f"  BSH @0x{off:X} sz={sz}: sub={sub_magic!r} label={label_bytes!r} +0x18=0x{v18:X} ({v18})")
    # +0x18 could be a file offset. Let's check if it points to something valid
    if v18 > 0 and v18 < len(data):
        m = data[v18:v18+4]
        print(f"    -> data at 0x{v18:X}: {m!r}")

# =========================================================
# 7) Look at BRXB (cinematic) blocks for meshes
# =========================================================
print("\n" + "=" * 70)
print("BRXB BLOCKS (cinematics - might contain meshes)")
print("=" * 70)

brxb_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] in (b'brxb', b'BRXB'):
        brxb_recs.append((off, sz, idx))

for off, sz, idx in brxb_recs:
    print(f"\n  BRXB @0x{off:X} size=0x{sz:X} ({sz} bytes)")
    hexdump(data, off, min(64, sz))

# =========================================================
# 8) Look for TBLB blocks
# =========================================================
print("\n" + "=" * 70)
print("TBLB BLOCKS")
print("=" * 70)

tblb_recs = []
for idx, lo in recs:
    tf, sz, off, pad = lib_recs[idx]
    if sz >= 4 and data[off:off+4] == b'TBLB':
        tblb_recs.append((off, sz, idx))

for off, sz, idx in tblb_recs:
    print(f"\n  TBLB @0x{off:X} size=0x{sz:X} ({sz} bytes)")
    hexdump(data, off, min(256, sz))
