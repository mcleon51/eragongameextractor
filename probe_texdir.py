import struct, re

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(path, 'rb') as f:
    data = f.read()
N = len(data)

# Dump 0x1300..0x1500 to see the texture directory start
print("=== bytes 0x1400..0x1460 ===")
b = data[0x1400:0x1460]
for i in range(0, len(b), 16):
    chunk = b[i:i+16]
    hexs = ' '.join("{:02X}".format(x) for x in chunk)
    asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
    print("{:08X}  {:<48}  {}".format(0x1400+i, hexs, asc))

# Find and show a few u32 tables near these reference offsets
print("\n=== u32 values around 0x1400..0x3C00 (where file-offsets appear) ===")
# Show all distinct u32 values at 0x1000..0x4000 that look like file offsets (>= 0x4000)
interesting = []
for off in range(0x1000, 0x4000, 4):
    v = struct.unpack_from('<I', data, off)[0]
    if 0x4000 <= v <= N and v != off:
        interesting.append((off, v))
print(f"found {len(interesting)} offset-like u32s in 0x1000..0x4000")
# show the ones in first 0x2000
for off, v in interesting[:80]:
    print(f"  @{off:06X}: {v:#x}")