import struct

def hexdump(data, base=0):
    for i in range(0, len(data), 16):
        chunk = data[i:i+16]
        hexs = ' '.join("{:02X}".format(x) for x in chunk)
        asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
        print("{:08X}  {:<48}  {}".format(base+i, hexs, asc))

files = {
    "audio_bnk": r"C:\Program Files (x86)\R.G. Element Arts\Eragon\audio\B1VOX.bnk",
    "audio_seg": r"C:\Program Files (x86)\R.G. Element Arts\Eragon\audio\B1C05.seg",
    "audio_ply": r"C:\Program Files (x86)\R.G. Element Arts\Eragon\audio\Shell.ply",
    "cine_brx": r"C:\Program Files (x86)\R.G. Element Arts\Eragon\cine\B1C00.brx",
    "cine_brx_big": r"C:\Program Files (x86)\R.G. Element Arts\Eragon\cine\B1C05.bsx",
    "cine_bsh": r"C:\Program Files (x86)\R.G. Element Arts\Eragon\cine\B1C05.bsh",
    "world_pcw": r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.pcw",
}
for name, path in files.items():
    with open(path, 'rb') as f:
        h = f.read(256)
    print("="*20, name, path.split('\\')[-1], "="*20)
    hexdump(h)
    print()
