import struct, sys, re

def analyze(path):
    with open(path, 'rb') as f:
        data = f.read()
    N = len(data)
    print(f"=== {path} ({N} bytes) ===")
    sig = data[:8]
    ver, ts1, ts2, z1, z2, nf1, nf2, hdsz = struct.unpack_from('<IIIIIIII', data, 8)
    print(f"ver={ver} totalsize={ts1}/{ts2} nf={nf1}/{nf2} hdsz(?)={hdsz}")
    hdr_off = 44
    # read candidate records as (u32,u32) pairs
    rec = []
    off = hdr_off
    while off + 8 <= len(data):
        a, b = struct.unpack_from('<II', data, off)
        if a == 0 and b == 0 and off > hdr_off:
            break
        rec.append((off, a, b))
        if len(rec) > 60: break
        off += 8
    print(f"-- first {len(rec)} (u32,u32) records @8B --")
    for o, a, b in rec[:40]:
        print(f"  @{o}: {a}  {b}")

    print("\n-- DDS magic offsets --")
    dds = [m.start() for m in re.finditer(b'DDS ', data)]
    print("DDS count:", len(dds), dds[:30])
    print("\n-- PCIM magic offsets --")
    pcm = [m.start() for m in re.finditer(b'PCIM', data)]
    print("PCIM count:", len(pcm), pcm[:30])
    print("\n-- other known magics --")
    for magic, name in [(b'DDS ', 'DDS'), (b'PCIM','PCIM'), (b'wad\x00','WAD'), (b'bank','BNK'), (b'seg\x00','SEG'), (b'brx','BRX'), (b'PCWB','PCWB')]:
        c = data.count(magic)
        if c: print(f"  {name}: {c}")

analyze(r"C:\Program Files (x86)\R.G. Element Arts\Eragon\wad\boot.wad")
