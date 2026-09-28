import struct, re

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(path, 'rb') as f:
    data = f.read()
N = len(data)

# Map large regions by scanning for magic boundaries
print("First PCIM at:", data.find(b'PCIM'))
print("Last PCIM:", [m.start() for m in re.finditer(b'PCIM', data)][-1])

# Show file size and count descriptors
# Let's understand the layout: after directory (40..40+5048=5088), data to 35000ish script, then 610304 textures
# Dump bytes 5088..5200 (start of descriptor data area)
print("\n=== bytes 5088..5248 ===")
b = data[5088:5248]
for i in range(0, len(b), 16):
    chunk = b[i:i+16]
    hexs = ' '.join("{:02X}".format(x) for x in chunk)
    asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
    print("{:08X}  {:<48}  {}".format(5088+i, hexs, asc))

# strings in the whole file - histogram of region distribution
print("\n=== number of .dds-lookalike and string regions ===")
# Let's find all ranges of script data by looking at 'sau' etc
print("count of 'sau' (script pref):", data.count(b'sau'))

# Look at what precedes the first PCIM block
print("\n=== bytes 610000..610400 (before first PCIM @610304) ===")
b = data[610000:610400]
for i in range(0, len(b), 16):
    chunk = b[i:i+16]
    hexs = ' '.join("{:02X}".format(x) for x in chunk)
    asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
    print("{:08X}  {:<48}  {}".format(610000+i, hexs, asc))
