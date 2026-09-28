import struct, re

path = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
with open(path, 'rb') as f:
    data = f.read()
N = len(data)

# directory records at offset 40, 8 bytes each
recs = []
for i in range(631):
    off, idx = struct.unpack_from('<II', data, 40 + i*8)
    recs.append((off, idx))
# region of file data referenced by records:
# offsets go from 5092 up to 15156 (data - the "library" area)
offsets = [r[0] for r in recs]
print("record offsets min/max:", min(offsets), max(offsets))

# Dump region 5092..6000 as text to look for names
region = data[5092:15156]
print("\n=== readable strings in descriptor-data region ===")
for m in re.finditer(rb'[\x20-\x7e]{5,}', region):
    s = m.group().decode('ascii', 'replace')
    print(f"  @{5092+m.start():7d} ({m.start():6d} in region): {s}")