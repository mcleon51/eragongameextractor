import struct, re

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\wad\boot.wad"
# boot.wad is the smallest wad - best for understanding full structure
with open(path, 'rb') as f:
    data = f.read()
N = len(data)
print("boot.wad size:", N)

# PCIM/new file descriptors in boot
pcim = [m.start() for m in re.finditer(b'PCIM', data)]
print("PCIM:", pcim)
dds = [m.start() for m in re.finditer(b'DDS ', data)]
print("DDS:", dds)

# Let's figure out the whole structure by walking. Header at 0..40.
# The descriptors area starts ~where? PCIM at 4096 has header 193, DDS at 4289.
# What's between 44 (end of header) and 4096 (first PCIM)? That's the directory + metadata.
# Let's dump 0..4096 in a compact way - find all non-zero areas.

# Print u32 layout of the directory region concisely as (offset, value) for interesting values
print("\n--- non-pattern u32 values in 0..4096 (every value) ---")
vals = struct.unpack_from('<1024I', data, 0)
for i, v in enumerate(vals):
    off = i*4
    if v != 0 and off < 260:
        print(f"  @{off:04X}: {v} (0x{v:X})")
