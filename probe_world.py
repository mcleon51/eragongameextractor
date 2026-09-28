import struct, re

def hexdump(data, base=0, n=None):
    if n is None:
        n = len(data)
    for i in range(0, min(n, len(data)), 16):
        chunk = data[i:i+16]
        hexs = ' '.join("{:02X}".format(b) for b in chunk)
        asc = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        print("{:08X}  {:<48}  {}".format(base+i, hexs, asc))

with open(r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad", 'rb') as f:
    data = f.read()
N = len(data)
print("BrCamp.wad size", N)

ver, ts1, ts2, z1, z2, nf1, nf2, hdrsz = struct.unpack_from('<IIIIIIII', data, 8)
print("ver", ver, "ts", ts1, ts2, "nf", nf1, nf2, "hdrsz", hdrsz)

print("\n--- bytes 36..140 ---")
hexdump(data[36:140], base=36)

print("\n--- magic distribution ---")
for magic, name in [(b'DDS ', 'DDS'), (b'PCIM','PCIM'), (b'PCWB','PCWB'), (b'wad\x00pc','WAD'), (b'brx','BRX'), (b'bank','BNK'), (b'.pcw','.pcw')]:
    print(name, data.count(magic))

print("\n--- DDS offsets (first 40) ---")
dds = [m.start() for m in re.finditer(b'DDS ', data)]
print(len(dds), dds[:40])
