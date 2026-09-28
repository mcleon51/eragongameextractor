import struct, sys, re

def hexdump(data, base=0, n=None):
    if n is None: n = len(data)
    for i in range(0, min(n, len(data)), 16):
        chunk = data[i:i+16]
        hexs = ' '.join(f"{b:02X}" for b in chunk)
        asc = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        print(f"{base+i:08X}  {hexs:<48}  {asc}")

def dump_head(path, n=256):
    with open(path, 'rb') as f:
        data = f.read(n)
    print(f"=== {path} ===")
    hexdump(data)

# several wads
dump_head(r"C:\Program Files (x86)\R.G. Element Arts\Eragon\wad\boot.wad", 160)
print()
dump_head(r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad", 200)
print()
dump_head(r"C:\Program Files (x86)\R.G. Element Arts\Eragon\wad\shell.wad", 120)
