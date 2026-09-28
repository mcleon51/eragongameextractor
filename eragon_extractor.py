#!/usr/bin/env python3
"""
Eragon (2006, Stormfront Studios) complete asset extractor.

Reverse-engineered archive formats:
  .wad  (sig 'wad\\x00pc\\x00\\x00')  — textures (PCIM+DDS), animations, scripts
  .pcw  (sig 'PCWB')                   — world geometry + embedded textures
  .bnk  (sig 'bankpc_\\x00')           — audio bank (name → .seg paths)
  .seg  (sig 'seg\\x00pc_\\x00')        — IMA ADPCM audio stream
  .brx  (sig 'brxb')                    — cinematic scene scripts
  .bsh  (sig 'BSH\\x00')               — .brx/.bsx reference manifest
  .ply  (sig 'playpc_\\x00')            — music/ambience playlists
  .bik                                — Bink video (standard format)

Usage:
    python eragon_extractor.py "C:\\Program Files (x86)\\R.G. Element Arts\\Eragon" output/
"""

import argparse, os, re, struct, sys, wave
import numpy as np

IMA_INDEX_ADJUST = np.array([-1,-1,-1,-1,2,4,6,8,-1,-1,-1,-1,2,4,6,8], dtype=np.int32)
IMA_STEP = np.array([
    7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,
    88,97,107,118,130,143,157,173,190,209,230,253,279,307,337,371,408,449,494,544,
    598,658,724,796,876,963,1060,1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,
    3024,3327,3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,
    12635,13899,15289,16824,18506,20356,22395,24633,27099,29810,32790
], dtype=np.int32)

def ima_decode(codes):
    out = np.empty(len(codes), dtype=np.int32)
    pred = idx = 0
    for i in range(len(codes)):
        c = int(codes[i])
        step = IMA_STEP[idx]
        diff = step >> 3
        if c & 1: diff += step >> 2
        if c & 2: diff += step >> 1
        if c & 4: diff += step
        pred += diff if not (c & 8) else -diff
        pred = max(-32768, min(32767, pred))
        idx = max(0, min(88, idx + int(IMA_INDEX_ADJUST[c])))
        out[i] = pred
    return out.astype(np.int16)

def decode_seg(data):
    assert data[:8] == b"seg\x00pc_\x00"
    (version, file_size, data_size, _zero, sample_rate, samples_per_ch,
     _zero2, channels, _one, _hdr_size) = struct.unpack_from('<10I', data, 0x08)
    name = data[0x38:0x40].split(b'\x00')[0].decode('ascii','replace')
    b = np.frombuffer(data[0x4000:0x4000+data_size], dtype=np.uint8)
    hi, lo = (b >> 4) & 0xF, b & 0xF
    if channels == 1:
        codes = np.empty(2*len(b), dtype=np.uint8)
        codes[0::2], codes[1::2] = hi, lo
        pcm = ima_decode(codes)
        frames = len(codes)
    else:
        l, r = ima_decode(hi), ima_decode(lo)
        pcm = np.empty(2*len(l), dtype=np.int16)
        pcm[0::2], pcm[1::2] = l, r
        frames = len(l)
    return {'name': name, 'rate': sample_rate, 'channels': channels, 'frames': frames}, pcm

def write_wav(path, rate, channels, pcm):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with wave.open(path, 'wb') as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.asarray(pcm, dtype=np.int16).tobytes())

class Stats:
    def __init__(self):
        self.items = {}
    def add(self, category, n=1):
        self.items[category] = self.items.get(category, 0) + n
    def report(self):
        total = 0
        for k, v in sorted(self.items.items()):
            print(f"  {k:24s} {v:6d}")
            total += v
        print(f"  {'TOTAL':24s} {total:6d}")


def dds_to_png(dds_bytes, out_png_path):
    """Convert an uncompressed BGRA8888 DDS to a PNG preview.

    Returns True on success. DXT/BCn compressed textures need a DDS-capable
    decoder (e.g. 'texture2d' or a DDS plugin) and are skipped here.
    """
    if dds_bytes[:4] != b'DDS ':
        return False
    height, width = struct.unpack_from('<II', dds_bytes, 12)
    fourcc = dds_bytes[84:88]
    if fourcc != b'\x00\x00\x00\x00':
        return False                      # compressed -> skip
    pix = dds_bytes[128:128 + width * height * 4]
    if len(pix) < width * height * 4:
        return False
    arr = np.frombuffer(pix, dtype=np.uint8).reshape(height, width, 4)
    os.makedirs(os.path.dirname(out_png_path) or '.', exist_ok=True)
    try:
        from PIL import Image
        img = Image.fromarray(arr[:, :, [2, 1, 0, 3]], 'RGBA')   # BGRA -> RGBA
        img.save(out_png_path)
        return True
    except Exception:
        return False

def extract_pcim_textures(data, out_dir, prefix='', png=False):
    """Extract inline PCIM+DDS from any data blob. Returns count."""
    count = 0
    for m in re.finditer(b'PCIM', data):
        p = m.start()
        if p + 197 > len(data):
            continue
        ver, p193, dds_bytes, _extra = struct.unpack_from('<IIII', data, p + 4)
        dds_start = p + 193
        if ver != 1 or data[dds_start:dds_start + 4] != b'DDS ':
            continue
        if dds_bytes < 128 or dds_start + dds_bytes > len(data):
            continue
        hdr_w, hdr_h = struct.unpack_from('<II', data, dds_start + 12)
        fourcc = data[dds_start + 84:dds_start + 88]
        fname = f'{prefix}{count:04d}_{hdr_w}x{hdr_h}.dds'
        if fourcc not in (b'\x00\x00\x00\x00', b'DXT1', b'DXT3', b'DXT5'):
            pass
        out_path = os.path.join(out_dir, fname)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'wb') as f:
            f.write(data[dds_start:dds_start + dds_bytes])
        if png:
            dds_to_png(data[dds_start:dds_start + dds_bytes],
                       os.path.join(out_dir, f'preview_{count:04d}.png'))
        count += 1
    return count

def extract_pcw(path, out_dir, png=False):
    with open(path, 'rb') as f:
        data = f.read()
    if data[:4] != b'PCWB':
        return 0
    tex_dir = []
    for m in re.finditer(b'PCIM', data):
        p = m.start()
        if p + 20 > len(data):
            continue
        ver, dds_p193, dds_bytes, dds_off = struct.unpack_from('<IIII', data, p + 4)
        if ver == 1 and dds_off + 4 <= len(data) and data[dds_off:dds_off+4] == b'DDS ':
            tex_dir.append((p, dds_off, dds_bytes))
    count = 0
    for i, (pcim_off, dds_off, dds_bytes) in enumerate(tex_dir):
        w, h = struct.unpack_from('<II', data, dds_off + 12)
        out_path = os.path.join(out_dir, f'tex_{i:04d}_{w}x{h}.dds')
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'wb') as f:
            f.write(data[dds_off:dds_off + dds_bytes])
        if png:
            dds_to_png(data[dds_off:dds_off + dds_bytes],
                       os.path.join(out_dir, f'preview_{i:04d}.png'))
        count += 1
    return count

def extract_wad(path, out_dir, png=False):
    with open(path, 'rb') as f:
        data = f.read()
    stats = Stats()
    tex_dir = []
    for m in re.finditer(b'PCIM', data):
        p = m.start()
        if p + 197 > len(data):
            continue
        ver, p193, dds_bytes, _ = struct.unpack_from('<IIII', data, p + 4)
        dds_start = p + 193
        if ver == 1 and dds_start + 4 <= len(data) and data[dds_start:dds_start + 4] == b'DDS ':
            tex_dir.append((p, dds_start, dds_bytes))
    tex_dir.sort(key=lambda x: x[1])
    for i, (pcim_off, dds_off, dds_bytes) in enumerate(tex_dir):
        w, h = struct.unpack_from('<II', data, dds_off + 12)
        out_path = os.path.join(out_dir, 'textures', f'tex_{i:04d}_{w}x{h}.dds')
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'wb') as f:
            f.write(data[dds_off:dds_off + dds_bytes])
        if png:
            dds_to_png(data[dds_off:dds_off + dds_bytes],
                       os.path.join(out_dir, 'textures', f'preview_{i:04d}.png'))
        stats.add('DDS textures', 1)
    for magic, tag in [(b'aniz','anim-set'),(b'hier','hierarchy'),(b'anim','clip'),(b'adat','keyframe')]:
        for m in re.finditer(re.escape(magic), data):
            off = m.start()
            if tag == 'anim-set' or tag == 'hierarchy':
                out_path = os.path.join(out_dir, 'anims', f'{tag}_{off:08X}.bin')
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                with open(out_path, 'wb') as f:
                    f.write(data[off:off+min(256, len(data)-off)])
                stats.add(f'Animation ({tag})', 1)
    return stats

def extract_all_banks(audio_dir, out_dir):
    stats = Stats()
    if not os.path.isdir(audio_dir):
        return stats
    for bnk_file in os.listdir(audio_dir):
        bnk_path = os.path.join(audio_dir, bnk_file)
        if bnk_file.lower().endswith('.bnk') and os.path.isfile(bnk_path):
            with open(bnk_path, 'rb') as f:
                data = f.read()
            seg_paths = []
            for sm in re.finditer(rb'([A-Za-z0-9_\\-]+\.seg)\x00', data):
                rel = sm.group(1).decode('ascii', 'replace').replace('\\', os.sep)
                seg_path = os.path.join(audio_dir, rel)
                if os.path.isfile(seg_path):
                    seg_paths.append(seg_path)
            for seg_path in seg_paths:
                try:
                    with open(seg_path, 'rb') as f:
                        seg_data = f.read()
                    if seg_data[:8] != b'seg\x00pc_\x00':
                        continue
                    h, pcm = decode_seg(seg_data)
                    wav_name = os.path.splitext(os.path.basename(seg_path))[0] + '.wav'
                    wav_path = os.path.join(out_dir, 'audio', wav_name)
                    write_wav(wav_path, h['rate'], h['channels'], pcm)
                    stats.add('Audio clips', 1)
                except Exception as e:
                    pass
            stats.add('Audio banks', 1)
    return stats

def main():
    ap = argparse.ArgumentParser(description='Eragon (2006) Complete Asset Extractor')
    ap.add_argument('game_dir', help='Path to Eragon game directory')
    ap.add_argument('output_dir', nargs='?', default='eragon_extracted', help='Output directory')
    ap.add_argument('--png', action='store_true', help='Write PNG previews for uncompressed textures')
    args = ap.parse_args()
    game = args.game_dir
    out = args.output_dir
    if not os.path.isdir(game):
        print(f"Error: {game} not found"); return 1
    stats = Stats()
    print(f"Extracting from {game} to {out}\n")
    worlds_dir = os.path.join(game, 'worlds')
    if os.path.isdir(worlds_dir):
        print("[Worlds]")
        for f in sorted(os.listdir(worlds_dir)):
            fpath = os.path.join(worlds_dir, f)
            if f.endswith('.pcw') and os.path.isfile(fpath):
                pcw_out = os.path.join(out, 'worlds', f[:-4], 'textures')
                n = extract_pcw(fpath, pcw_out, png=args.png)
                stats.add('PCW textures', n)
                print(f"  {f}: {n} textures")
            elif f.endswith('.wad') and os.path.isfile(fpath):
                wad_out = os.path.join(out, 'worlds', f[:-4])
                wstats = extract_wad(fpath, wad_out, png=args.png)
                for k, v in wstats.items.items():
                    stats.add(k, v)
                print(f"  {f}: {sum(wstats.items.values())} items")
    for subdir in ['wad', 'wad/ru', 'wad/ru/lo', 'wad/ru/med']:
        subdir_path = os.path.join(game, subdir)
        if os.path.isdir(subdir_path):
            print(f"\n[{subdir}]")
            for f in sorted(os.listdir(subdir_path)):
                fpath = os.path.join(subdir_path, f)
                if f.endswith('.wad') and os.path.isfile(fpath):
                    wad_out = os.path.join(out, subdir, f[:-4])
                    wstats = extract_wad(fpath, wad_out, png=args.png)
                    for k, v in wstats.items.items():
                        stats.add(k, v)
                    print(f"  {f}: {sum(wstats.items.values())} items")
    audio_dir = os.path.join(game, 'audio')
    print("\n[Audio]")
    astats = extract_all_banks(audio_dir, out)
    for k, v in astats.items.items():
        stats.add(k, v)
    print(f"  {sum(astats.items.values())} items")
    cine_dir = os.path.join(game, 'cine')
    if os.path.isdir(cine_dir):
        print("\n[Cinematics]")
        brx_count = 0
        for f in sorted(os.listdir(cine_dir)):
            fpath = os.path.join(cine_dir, f)
            if f.endswith(('.brx', '.bsx')) and os.path.isfile(fpath):
                out_path = os.path.join(out, 'cinematics', f)
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                import shutil
                shutil.copy2(fpath, out_path)
                brx_count += 1
            elif f.endswith('.bsh') and os.path.isfile(fpath):
                out_path = os.path.join(out, 'cinematics', f)
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                import shutil
                shutil.copy2(fpath, out_path)
                brx_count += 1
        stats.add('Cinematic files', brx_count)
        print(f"  {brx_count} files")
    fmv_dir = os.path.join(game, 'fmv')
    if os.path.isdir(fmv_dir):
        print("\n[Videos]")
        vid_count = 0
        for root, _, files in os.walk(fmv_dir):
            for f in files:
                fpath = os.path.join(root, f)
                rel = os.path.relpath(fpath, game)
                out_path = os.path.join(out, rel)
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                import shutil
                shutil.copy2(fpath, out_path)
                vid_count += 1
        stats.add('Video files', vid_count)
        print(f"  {vid_count} files")
    print("\n[Other files]")
    other_count = 0
    for f in ['Logo.png', '5.ico', 'Icon.ico']:
        fpath = os.path.join(game, f)
        if os.path.isfile(fpath):
            out_path = os.path.join(out, 'images', f)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            import shutil
            shutil.copy2(fpath, out_path)
            other_count += 1
    for i in range(1, 6):
        bmp = os.path.join(game, f'{i}.bmp')
        if os.path.isfile(bmp):
            out_path = os.path.join(out, 'images', f'{i}.bmp')
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            import shutil
            shutil.copy2(bmp, out_path)
            other_count += 1
    stats.add('Image files', other_count)
    print(f"  {other_count} files")
    print("\n=== Extraction Summary ===")
    stats.report()
    return 0

if __name__ == '__main__':
    sys.exit(main())
