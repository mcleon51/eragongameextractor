#!/usr/bin/env python3
"""Explore NM40 bank structure in BrCamp.wad"""
import struct, sys

WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(WAD, "rb") as f:
    data = f.read()

def hexfloat(v):
    f = struct.unpack_from('<f', struct.pack('<I', v))[0]
    return f"{f:.6f}"

def scan_region(name, data, base, offset, count, stride=4):
    print(f"\n--- {name} @0x{base+offset:X} ---")
    for i in range(count):
        v = struct.unpack_from('<I', data, base + offset + i*stride)[0]
        fv = struct.unpack_from('<f', data, base + offset + i*stride)[0]
        tag = ""
        if -100 < fv < 100 and fv != 0.0 and abs(fv) > 0.0001:
            tag = f" float={fv:.6f}"
        elif v == 0:
            tag = " =0"
        print(f"  +0x{offset+i*stride:04X} = 0x{v:08X} ({v:12d}){tag}")

# NM40 for Eragon: @0x5000 size=0x78000
nm40_off = 0x5000
nm40_size = 0x78000
end = nm40_off + nm40_size

print(f"NM40 block for Eragon: 0x{nm40_off:X} size=0x{nm40_size:X}")
print(f"Block ends at: 0x{end:X}")

# +0x08 is packed u16 pair
w8 = struct.unpack_from('<I', data, nm40_off + 0x08)[0]
print(f"+0x08 = 0x{w8:08X} lo16={w8&0xFFFF} hi16={(w8>>16)&0xFFFF}")

# +0x20 pair
w20 = struct.unpack_from('<I', data, nm40_off + 0x20)[0]
print(f"+0x20 = 0x{w20:08X} lo16={w20&0xFFFF} hi16={(w20>>16)&0xFFFF}")

# +0x24 pair
w24 = struct.unpack_from('<I', data, nm40_off + 0x24)[0]
print(f"+0x24 = 0x{w24:08X} lo16={w24&0xFFFF} hi16={(w24>>16)&0xFFFF}")

# Header fields
scan_region("Header", data, nm40_off, 0x00, 16)

# Table region at +0x40 (header says +0x30 = 0x40, +0x3C = 0xB8)
# Let's see what 0xB8 = 184 could be
# If it's a stride or count
print(f"\n+0x34 = 0xCC (204)")
print(f"+0x38 = 0x6CC (1740)")
print(f"+0x3C = 0xB8 (184)")

# If +0x3C = 184 is a table entry stride...
# and there are some number of entries starting at +0x40...
# 204 * 184 = 37536... that's close to nothing useful
# Maybe +0x34 is the number of entries and +0x3C is stride?
# Or maybe +0x38 is the byte offset to a sub-table

# Let's just look at various offsets for float patterns
print("\n=== SCANNING FOR FLOAT DATA ===")

# Search from +0x40 in the "table" region
scan_region("Table at +0x40", data, nm40_off, 0x40, 30)

# Let's try to understand +0x28 and +0x2C
# +0x28 = 0x3000 (12288), +0x2C = 0x75000 (479232)
# Could +0x28 be the offset to animation data and +0x2C be its size?
# Or they could be total_frames and frame_size
w28 = struct.unpack_from('<I', data, nm40_off + 0x28)[0]
w2c = struct.unpack_from('<I', data, nm40_off + 0x2C)[0]
print(f"\n+0x28 = 0x{w28:X} ({w28})")
print(f"+0x2C = 0x{w2c:X} ({w2c})")

# Let's look at the data at +0x3000 which seems like the main data area
scan_region("Data at +0x3000", data, nm40_off, 0x3000, 60)

# Also check around +0xB8 (= 0xB8 could be another region)
scan_region("Data at +0xB8", data, nm40_off, 0xB8, 30)

# Let's try scanning the whole block for sequences of plausible floats
# A quaternion frame for one bone would be 7 floats (pos xyz + quat xyzw)
# Look for runs of floats in range [-2, 2]
print("\n=== SCANNING FOR QUATERNION/POSITION FLOAT SEQUENCES ===")
float_run_start = None
float_runs = []
i = 0
while nm40_off + i + 28 <= end:
    vals = struct.unpack_from('<7f', data, nm40_off + i)
    is_seven_floats = all(-10 < v < 10 for v in vals)
    if is_seven_floats and any(abs(v) > 0.001 for v in vals):
        # Check if they look like pos+quat
        qx, qy, qz, qw = vals[3], vals[4], vals[5], vals[6]
        qnorm = (qx*qx + qy*qy + qz*qz + qw*qw) ** 0.5
        if 0.8 < qnorm < 1.2 or qnorm > 1.5:
            if float_run_start is None:
                float_run_start = i
    else:
        if float_run_start is not None:
            run_len = i - float_run_start
            if run_len >= 28:
                float_runs.append((float_run_start, run_len))
            float_run_start = None
    i += 4
if float_run_start is not None:
    run_len = i - float_run_start
    if run_len >= 28:
        float_runs.append((float_run_start, run_len))

print(f"Found {len(float_runs)} float sequences:")
for start, length in float_runs[:20]:
    print(f"  +0x{start:05X} length={length} bytes ({length//4} words, {length//28} bones?)")
    # dump first few "bones" worth
    for b in range(min(3, length // 28)):
        vals = struct.unpack_from('<7f', data, nm40_off + start + b*28)
        qx, qy, qz, qw = vals[3], vals[4], vals[5], vals[6]
        qnorm = (qx*qx + qy*qy + qz*qz + qw*qw) ** 0.5
        print(f"    bone {b}: pos=({vals[0]:.4f}, {vals[1]:.4f}, {vals[2]:.4f}) quat=({qx:.4f}, {qy:.4f}, {qz:.4f}, {qw:.4f}) norm={qnorm:.4f}")

print("\nDone.")
