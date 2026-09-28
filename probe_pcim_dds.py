import struct, re

with open(r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad", 'rb') as f:
    data = f.read()

pcim = data.find(b'PCIM')
print("PCIM at", pcim, hex(pcim))
# PCIM header
hdr = data[pcim:pcim+256]
for i in range(0, 256, 16):
    chunk = hdr[i:i+16]
    hexs = ' '.join("{:02X}".format(x) for x in chunk)
    asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
    print("{:08X}  {:<48}  {}".format(pcim+i, hexs, asc))

magic, ver = struct.unpack_from('<4sI', data, pcim)
print("magic", magic, "ver", ver)
# try floats
f1,f2 = struct.unpack_from('<ff', data, pcim+8)
print("floats at +8:", f1, f2)

# find DDS offset
d = data.find(b'DDS ', pcim, pcim+400)
print("DDS at", d, "delta", d-pcim)

# parse DDS header
ddsh = data[d:d+128]
m = struct.unpack_from('<4sI7I', ddsh, 0)
print("DDS magic:", m[0], "size:", m[1], "flags:", hex(m[2]))
height, width = struct.unpack_from('<II', ddsh, 12+4)
print("height", height, "width", width)
pitch = struct.unpack_from('<I', ddsh, 20)[0]
print("pitchOrLinearSize:", pitch)
# pixel format at 76
pf_fourcc = struct.unpack_from('<4s', ddsh, 84)[0]
pf_size = struct.unpack_from('<I', ddsh, 80)[0]
print("pixelformat size:", pf_size, "fourcc:", pf_fourcc)
caps = struct.unpack_from('<I', ddsh, 108)[0]
print("caps:", hex(caps), "mipcount:", struct.unpack_from('<I', ddsh, 28)[0])
