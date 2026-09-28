#!/usr/bin/env python3
"""
Eragon (2006, Stormfront) asset processor.

Extracts resources from individual game files, preserving the in-game folder
layout so output mirrors the original tree:

    Output/<game-root-folder>/<relative in-game path>/<resource subfolders>

e.g. (root folder of the game = "Eragon")
    Output/Eragon/worlds/BrCamp.wad/textures/tex_0000_512x512.dds
    Output/Eragon/wad/boot/textures/tex_0000_128x64.dds
    Output/Eragon/audio/SH1_M_01.wav
    Output/Eragon/cine/B1C00.brx

For standalone files dropped in by the user when no game root is known, the
relative sub-path is taken from the first listing below that matches a folder
component of the file's path; otherwise resources go into the base output dir.

Logging is delegated to a caller-supplied callback so the GUI can show it live.
"""

import os
import re
import struct
import shutil

import numpy as np

# ---------------------------------------------------------------- audio codec
IMA_INDEX_ADJUST = np.array([-1,-1,-1,-1,2,4,6,8,-1,-1,-1,-1,2,4,6,8],
                            dtype=np.int32)
IMA_STEP = np.array([
    7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,
    80,88,97,107,118,130,143,157,173,190,209,230,253,279,307,337,371,408,449,
    494,544,598,658,724,796,876,963,1060,1166,1282,1411,1552,1707,1878,2066,
    2272,2499,2749,3024,3327,3660,4026,4428,4871,5358,5894,6484,7132,7845,
    8630,9493,10442,11487,12635,13899,15289,16824,18506,20356,22395,24633,
    27099,29810,32790], dtype=np.int32)

# folder names (as they appear in the game) that identify where a file lives
KNOWN_SUBFOLDERS = ("wad", "worlds", "audio", "cine", "fmv", "savegames")


def ima_decode(codes):
    out = np.empty(len(codes), dtype=np.int32)
    pred = idx = 0
    for i in range(len(codes)):
        c = int(codes[i])
        step = IMA_STEP[idx]
        diff = step >> 3
        if c & 1:
            diff += step >> 2
        if c & 2:
            diff += step >> 1
        if c & 4:
            diff += step
        pred += diff if not (c & 8) else -diff
        pred = max(-32768, min(32767, pred))
        idx = max(0, min(88, idx + int(IMA_INDEX_ADJUST[c])))
        out[i] = pred
    return out.astype(np.int16)


def decode_seg(data):
    assert data[:8] == b"seg\x00pc_\x00", "not a .seg file"
    (_, _fs, data_size, _zero, sample_rate, _spc,
     _z2, channels, _one, _hs) = struct.unpack_from('<10I', data, 0x08)
    name = data[0x38:0x40].split(b'\x00')[0].decode('ascii', 'replace')
    b = np.frombuffer(data[0x4000:0x4000 + data_size], dtype=np.uint8)
    hi, lo = (b >> 4) & 0xF, b & 0xF
    if channels == 1:
        codes = np.empty(2 * len(b), dtype=np.uint8)
        codes[0::2], codes[1::2] = hi, lo
        pcm = ima_decode(codes)
        frames = len(codes)
    else:
        l, r = ima_decode(hi), ima_decode(lo)
        pcm = np.empty(2 * len(l), dtype=np.int16)
        pcm[0::2], pcm[1::2] = l, r
        frames = len(l)
    return {'name': name, 'rate': sample_rate, 'channels': channels,
            'frames': frames}, pcm


def _write_wav(path, rate, channels, pcm):
    import wave
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with wave.open(path, 'wb') as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.asarray(pcm, dtype=np.int16).tobytes())


# ---------------------------------------------------------------- dds helper
def dds_to_png(dds_bytes, out_png_path):
    """Convert an uncompressed BGRA8888 DDS to a PNG. Returns True on success."""
    if dds_bytes[:4] != b'DDS ':
        return False
    height, width = struct.unpack_from('<II', dds_bytes, 12)
    if dds_bytes[84:88] != b'\x00\x00\x00\x00':
        return False                      # compressed -> skip
    pix = dds_bytes[128:128 + width * height * 4]
    if len(pix) < width * height * 4:
        return False
    arr = np.frombuffer(pix, dtype=np.uint8).reshape(height, width, 4)
    os.makedirs(os.path.dirname(out_png_path) or '.', exist_ok=True)
    try:
        from PIL import Image
        Image.fromarray(arr[:, :, [2, 1, 0, 3]], 'RGBA').save(out_png_path)
        return True
    except Exception:
        return False


# ------------------------------------------------------------- path inference
def infer_base_path(file_path, game_root=None):
    """Return the in-game directory of the file (relative, no filename).

    Priority:
      1. If game_root is given and file_path lies inside it, use the directory
         relative to the game root. For '.../Eragon/worlds/BrCamp.wad' this
         yields 'worlds'.
      2. Otherwise find the first known game sub-folder in the path and use
         everything after it (so '.../wad/ru/boot.wad' yields 'wad/ru').
      3. Fallback to ''.

    The archive name itself is NOT included here; container processors append
    it (so a wad lands under <game folder>/<archive name>/textures/...).
    """
    fp = os.path.normpath(file_path)
    comps = fp.split(os.sep)
    if game_root:
        gr = os.path.normpath(game_root)
        try:
            rel = os.path.relpath(fp, gr)
            if not rel.startswith('..'):
                dirn = os.path.dirname(rel)
                return dirn.replace('\\', '/') if dirn else ''
        except ValueError:
            pass
    for known in KNOWN_SUBFOLDERS:
        for i, c in enumerate(comps):
            if c.lower() == known and i + 1 < len(comps):
                # path is <...>/<known>/<rest...> ; everything after the
                # known root keeps the archive's own folder too
                return '/'.join(comps[i + 1:len(comps) - 1])
    return ''


def process_file(file_path, base_out_dir, game_root=None, png=False,
                 log=print, report=None):
    """Extract all resources from a single game file.

    `base_out_dir` is the Output directory. The in-game sub-structure is
    recreated under it. Returns an int count of extracted resources.
    """
    if not os.path.isfile(file_path):
        log(f"[skip] not a file: {file_path}")
        return 0
    ext = os.path.splitext(file_path)[1].lower()
    rel = infer_base_path(file_path, game_root)
    out_parent = os.path.join(base_out_dir, rel) if rel else base_out_dir
    # containers get their own subfolder named after the archive
    container = ext in ('.wad', '.pcw', '.bnk')
    if container:
        stem = os.path.splitext(os.path.basename(file_path))[0]
        out_parent = os.path.join(out_parent, stem)
    count = 0
    try:
        if ext == '.wad':
            count = _process_wad(file_path, out_parent, png, log)
        elif ext == '.pcw':
            count = _process_pcw(file_path, out_parent, png, log)
        elif ext == '.seg':
            count = _process_seg(file_path, out_parent, log)
        elif ext == '.bnk':
            count = _process_bnk(file_path, out_parent, log)
        elif ext == '.ply':
            pass
        elif ext in ('.brx', '.bsx', '.bsh'):
            count = _copy_file(file_path, out_parent, log)
        elif ext == '.bik':
            count = _copy_file(file_path, out_parent, log)
        elif ext in ('.bmp', '.png', '.ico'):
            count = _copy_file(file_path, out_parent, log)
        else:
            log(f"[skip] unsupported type: {file_path}")
        if report:
            report(count)
        return count
    except Exception as e:
        log(f"[error] {file_path}: {e}")
        if report:
            report(0)
        return 0


def _copy_file(file_path, out_parent, log):
    out_path = os.path.join(out_parent, os.path.basename(file_path))
    os.makedirs(out_parent, exist_ok=True)
    shutil.copy2(file_path, out_path)
    log(f"  {os.path.basename(file_path)}")
    return 1


def _process_wad(file_path, out_parent, png, log):
    with open(file_path, 'rb') as f:
        data = f.read()
    count = 0
    tex_dir = []
    for m in re.finditer(b'PCIM', data):
        p = m.start()
        if p + 197 > len(data):
            continue
        ver, _p193, dds_bytes, _extra = struct.unpack_from('<IIII', data, p + 4)
        dds_start = p + 193
        if ver == 1 and data[dds_start:dds_start + 4] == b'DDS ':
            if 128 <= dds_bytes <= len(data) - dds_start:
                tex_dir.append((dds_start, dds_bytes))
    tex_dir.sort(key=lambda x: x[1])
    for i, (dds_off, dds_bytes) in enumerate(tex_dir):
        w, h = struct.unpack_from('<II', data, dds_off + 12)
        tdir = os.path.join(out_parent, 'textures')
        dds_path = os.path.join(tdir, f'tex_{i:04d}_{w}x{h}.dds')
        os.makedirs(tdir, exist_ok=True)
        with open(dds_path, 'wb') as f:
            f.write(data[dds_off:dds_off + dds_bytes])
        if png:
            dds_to_png(data[dds_off:dds_off + dds_bytes],
                       os.path.join(tdir, f'preview_{i:04d}.png'))
        count += 1
    log(f"  {os.path.basename(file_path)}: {count} textures")
    return count


def _process_pcw(file_path, out_parent, png, log):
    with open(file_path, 'rb') as f:
        data = f.read()
    if data[:4] != b'PCWB':
        return 0
    tex = []
    for m in re.finditer(b'PCIM', data):
        p = m.start()
        if p + 20 > len(data):
            continue
        ver, _p193, dds_bytes, dds_off = struct.unpack_from('<IIII', data, p + 4)
        if ver == 1 and dds_off + dds_bytes <= len(data) \
                and data[dds_off:dds_off + 4] == b'DDS ':
            tex.append((dds_off, dds_bytes))
    count = 0
    tdir = os.path.join(out_parent, 'textures')
    for i, (dds_off, dds_bytes) in enumerate(tex):
        w, h = struct.unpack_from('<II', data, dds_off + 12)
        dds_path = os.path.join(tdir, f'tex_{i:04d}_{w}x{h}.dds')
        os.makedirs(tdir, exist_ok=True)
        with open(dds_path, 'wb') as f:
            f.write(data[dds_off:dds_off + dds_bytes])
        if png:
            dds_to_png(data[dds_off:dds_off + dds_bytes],
                       os.path.join(tdir, f'preview_{i:04d}.png'))
        count += 1
    log(f"  {os.path.basename(file_path)}: {count} textures")
    return count


def _process_seg(file_path, out_parent, log):
    with open(file_path, 'rb') as f:
        data = f.read()
    if data[:8] != b'seg\x00pc_\x00':
        return 0
    h, pcm = decode_seg(data)
    wav_name = os.path.splitext(os.path.basename(file_path))[0] + '.wav'
    out_path = os.path.join(out_parent, wav_name)
    _write_wav(out_path, h['rate'], h['channels'], pcm)
    log(f"  {wav_name}: {h['channels']}ch {h['rate']}Hz "
        f"{h['frames'] / h['rate']:.2f}s")
    return 1


def _process_bnk(file_path, out_parent, log):
    """A .bnk references .seg files. Decode each referenced seg that exists.

    The referenced seg paths (relative to the audio root) are embedded in the
    bank. Their original sub-folders are recreated under the bank's folder.
    """
    with open(file_path, 'rb') as f:
        data = f.read()
    if data[:8] != b'bankpc_\x00':
        return 0
    audio_root = os.path.dirname(file_path)
    count = 0
    seen = set()
    for sm in re.finditer(rb'([A-Za-z0-9_\\-]+\.seg)\x00', data):
        rel = sm.group(1).decode('ascii', 'replace').replace('\\', os.sep)
        if rel in seen:
            continue
        seen.add(rel)
        seg_path = os.path.join(audio_root, rel)
        if not os.path.isfile(seg_path):
            log(f"  [missing] {rel}")
            continue
        try:
            with open(seg_path, 'rb') as f:
                sd = f.read()
            if sd[:8] != b'seg\x00pc_\x00':
                continue
            h, pcm = decode_seg(sd)
            # keep the seg's own sub-folder relative to audio root
            rel_dir = os.path.dirname(rel)
            target = os.path.join(out_parent, rel_dir) if rel_dir else out_parent
            wav_name = os.path.splitext(os.path.basename(rel))[0] + '.wav'
            _write_wav(os.path.join(target, wav_name), h['rate'],
                       h['channels'], pcm)
            count += 1
            log(f"  {rel} -> {h['channels']}ch {h['rate']}Hz")
        except Exception as e:
            log(f"  [error] {rel}: {e}")
    return count


def build_game_file_list(game_root):
    """Return all processable files under game_root, ordered for a full export."""
    files = []
    for root, _dirs, fnames in os.walk(game_root):
        for fn in fnames:
            ext = os.path.splitext(fn)[1].lower()
            if ext in ('.wad', '.pcw', '.seg', '.bnk', '.brx', '.bsx', '.bsh',
                       '.ply', '.bik', '.bmp', '.png', '.ico'):
                files.append(os.path.join(root, fn))
    return sorted(files)
