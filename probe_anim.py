import struct

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(path, 'rb') as f:
    data = f.read()
N = len(data)

# aniz at 0x7D000
for off in [0x7D000]:
    print(f"=== aniz @{off:#x} ===")
    b = data[off:off+64]
    for i in range(0, len(b), 16):
        chunk = b[i:i+16]
        hexs = ' '.join("{:02X}".format(x) for x in chunk)
        asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
        print("{:08X}  {:<48}  {}".format(off+i, hexs, asc))
print("\n=== hier @0x7D040 ===")
off = 0x7D040
b = data[off:off+64]
for i in range(0, len(b), 16):
    chunk = b[i:i+16]
    hexs = ' '.join("{:02X}".format(x) for x in chunk)
    asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
    print("{:08X}  {:<48}  {}".format(off+i, hexs, asc))

# what is between 0x7D000 (aniz) and next aniz at 0x47B000?
# anim blocks near 0x81740. Show first anim block
print("\n=== anim @0x81740 ===")
off = 0x81740
b = data[off:off+64]
for i in range(0, len(b), 16):
    chunk = b[i:i+16]
    hexs = ' '.join("{:02X}".format(x) for x in chunk)
    asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
    print("{:08X}  {:<48}  {}".format(off+i, hexs, asc))

# region between 0x7D000 and next magic - find length via next PCIM/anim structure
print("\n=== strings around 0x7D000-0x7D040 ===")
import re
region = data[0x7D040:0x7D800]
for m in re.finditer(rb'[\x20-\x7e]{4,}', region):
    print(f"  @{0x7D040+m.start():7d}: {m.group().decode('ascii','replace')}")