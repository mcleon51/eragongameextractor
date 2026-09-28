import struct, re

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(path, 'rb') as f:
    data = f.read()
N = len(data)

ver, ts1, ts2, z1, z2, nf1, nf2, hdrsz = struct.unpack_from('<IIIIIIII', data, 8)
print("nf", nf1, "hdrsz", hdrsz, "size", N)

# records start at offset 40 (header is 40 bytes: 8 sig + 8 u32)
rec_start = 40
recs = []
for i in range(nf1):
    off, x = struct.unpack_from('<II', data, rec_start + i*8)
    recs.append((off, x))

print("first 30 recs:", recs[:30])
offs = [r[0] for r in recs]
print("monotonic?", all(offs[i] <= offs[i+1] for i in range(len(offs)-1)))
print("last offset:", offs[-1], "N:", N)

# byte ranges where files lie, show some 16-byte file contents
for i in [0,1,2,3,4,5]:
    s = offs[i]
    e = offs[i+1] if i+1 < len(offs) else N
    print(f"rec{i} off={s} size={e-s}: {data[s:e].hex()}")

# Where do PCIM offsets sit relative to records?
pcim = [m.start() for m in re.finditer(b'PCIM', data)]
print("\nPCIM offsets:", len(pcim), pcim[:10])
# find the largest record offset less than first pcim
def prev_off(o):
    lo = [x for x in offs if x <= o]
    return max(lo) if lo else None
for o in pcim[:5]:
    po = prev_off(o)
    print(f"PCIM@{o} -> previous record off={po} delta={o-po}")

# Find readable strings
print("\n--- strings in last 300KB ---")
strings = re.findall(rb'[\x20-\x7e]{4,}', data[-300000:])
print(len(strings), "strings")
print("\n".join(s.decode('ascii','replace') for s in strings[:80]))
