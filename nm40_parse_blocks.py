import struct

WAD = r"C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.wad"
data = open(WAD, "rb").read()

BANKS = [
    (0x5000, "Eragon 86"), (0x3FF000, "Murtagh 86"), (0x6E5000, "Saphira 97"),
    (0x921000, "UrgalA 59"), (0xA7C000, "UrgalB 59"), (0xBB9000, "UrgalC 59"),
    (0xCF8000, "UrgalD 59"),
]

for nm, name in BANKS:
    print("== %-12s @" % name, hex(nm))
    hdr = struct.unpack_from("<%dI" % (0x3000 // 4), data, nm)
    print("  hdr: 0x08=(%d,%d) 0x30=%d 0x34=%d 0x38=%d 0x3C=%d" %
          (hdr[2] & 0xFFFF, hdr[2] >> 16, hdr[0x30 // 4], hdr[0x34 // 4],
           hdr[0x38 // 4], hdr[0x3C // 4]))
    # walk PCRD blocks region
    pos = nm + 0x2B0
    blocks = []
    while pos < nm + 0x3000 - 8:
        tag = data[pos:pos + 4]
        if tag in (b"PCRD", b"IJPC"):
            f = struct.unpack_from("<7I", data, pos + 4)
            blocks.append((pos - nm, tag, f))
            pos += 8 + 7 * 4
        else:
            pos += 4
    print("  PCRD/IJPC blocks:", len(blocks))
    for rel, tag, f in blocks[:6]:
        print("    rel %#6x %-4s v=%d c1=%d c2=%d c3=%d a1=%#x a2=%#x"
              % (rel, tag.decode(), f[0], f[1], f[2], f[3], f[4], f[5]))
    if len(blocks) > 6:
        print("    ... (%d more)" % (len(blocks) - 6))
    # parent-like u16 run
    head = struct.unpack_from("<6I", data, nm + 0)


if __name__ == "__main__":
    pass