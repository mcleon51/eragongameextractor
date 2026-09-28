import struct, sys, re

def hexdump(data, base=0, n=None):
    if n is None: n = len(data)
    for i in range(0, min(n, len(data)), 16):
        chunk = data[i:i+16]
        hexs = ' '.join(f"{b:02X}" for b in chunk)
        asc = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        print(f"{base+i:08X}  {hexs:<48}  {asc}")

with open(r"C:\Program Files (x86)\R.G. Element Arts\Eragon\wad\boot.wad", 'rb') as f:
    data = f.read()

# Dump region around header/directory 0..4096 selectively
print("=== bytes 40..200 ===")
hexdump(data[40:200], base=40)
print("\n=== bytes 4096..4360 (first PCIM) ===")
hexdump(data[4096:4360], base=4096)
