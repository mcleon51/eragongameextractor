import struct, re

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(path, 'rb') as f:
    data = f.read()
N = len(data)

# Find references to some texture offset, e.g. 0x95000 = 610304 and 0x199000=1675264
targets = [0x95000, 0x199000, 0x29A000, 0x371000]
for t in targets:
    # search u32 LE and BE representations
    le = struct.pack('<I', t)
    be = struct.pack('>I', t)
    locs_le = [m.start() for m in re.finditer(re.escape(le), data)]
    locs_be = [m.start() for m in re.finditer(re.escape(be), data)]
    print(f"target {t:#x}: LE refs={len(locs_le)} {[hex(x) for x in locs_le[:10]]}")
    if locs_be: print(f"           BE refs={len(locs_be)} {[hex(x) for x in locs_be[:5]]}")