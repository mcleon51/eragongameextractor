import struct, re

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(path, 'rb') as f:
    data = f.read()
N = len(data)

ver, ts1, ts2, z1, z2, nf1, nf2, hdrsz = struct.unpack_from('<IIIIIIII', data, 8)
print("nf", nf1, "hdrsz", hdrsz, "size", N)

hdr_off = hdrsz  # 44
recs = []
for i in range(nf1):
    off, idx = struct.unpack_from('<II', data, hdr_off + i*8)
    recs.append((off, idx))

offsets = [r[0] for r in recs]
print("first 20 (off,idx):", recs[:20])
print("monotonic ascending?", all(offsets[i] <= offsets[i+1] for i in range(len(offsets)-1)))
print("last offset:", offsets[-1])

# file spans
sizes = []
for i in range(len(offsets)):
    start = offsets[i]
    end = offsets[i+1] if i+1 < len(offsets) else N
    sizes.append(end - start)
print("min/max size:", min(sizes), max(sizes))
print("sum of sizes (via offsets):", sum(sizes))

# Check: how many directory offsets point to PCIM magic
pcim_at_rec = sum(1 for o in offsets if data[o:o+4] == b'PCIM')
dds_at_rec = sum(1 for o in offsets if data[o:o+4] == b'DDS ')
print("records starting with PCIM:", pcim_at_rec, "with DDS:", dds_at_rec, "of", len(offsets))

# PCIM magic occurrences NOT at a record start
pcim_all = [m.start() for m in re.finditer(b'PCIM', data)]
not_at = [o for o in pcim_all if o not in set(offsets) and o != 0 and o not in range(0, hdr_off)]
print("total PCIM:", len(pcim_all), "not at record start:", len(not_at), not_at[:20])

# Show records around where PCIM files are
pcim_set = set(pcim_all)
rec_with_pcim = [(o, i) for o, i in recs if o in pcim_set]
print("example records with PCIM at start (first 10):", rec_with_pcim[:10])
