import struct, re

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(path, 'rb') as f:
    data = f.read()
N = len(data)

def fmt(o): return f"0x{o:X}"

# Scan for each magic
magics = {
    b'PCIM': 'PCIM-texture',
    b'DDS ': 'DDS',
    b'seg\x00pc': 'seg-audio',
    b'bankpc': 'bnk-audio',
    b'playpc': 'ply',
    b'brxb': 'brx-cine',
    b'wad\x00pc': 'wad',
    b'PCWB': 'pcw',
    b'aniz': 'anim-aniz',
    b'anim': 'anim-anim',
    b'hier': 'anim-hier',
    b'adat': 'anim-adat',
}
print("=== magic occurrences (first 25 each, with file offset) ===")
for magic, name in magics.items():
    occ = [m.start() for m in re.finditer(re.escape(magic), data)]
    print(f"{name:16s} count={len(occ):5d}  first10: {[fmt(x) for x in occ[:10]]}")

# PCIM blocks: verify sizes sum to make sense
print("\n=== PCIM blocks: offset, embedded DDS offset, dds_bytes ===")
for m in re.finditer(b'PCIM', data):
    p = m.start()
    ver, p193, dby, noff_placeholder = struct.unpack_from('<IIII', data, p+4)
    # For .wad inline form: p193 = offset of DDS from PCIM start (=193 usually), and there's no file offset field
    # Actually for wad inline: PCIM,ver,dds+193,dds_bytes,193 -> then DDS at p+193
    dds_at = p + 193
    if data[dds_at:dds_at+4] == b'DDS ':
        # read dds dims
        h_, w_ = struct.unpack_from('<II', data, dds_at+12)
        print(f"  PCIM@{p:8X} dds@{dds_at:8X} bytes={dby:8d} {w_}x{h_}")
