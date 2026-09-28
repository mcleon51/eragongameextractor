#!/usr/bin/env python3
"""
Eragon (2006) audio extractor / decoder.

Reverses the Stormfront Studios "bankpc_/segpc_/playpc_" audio containers used
by the PC version of Eragon.  Sound *data* lives only in ".seg" files; ".bnk"
files are name+path banks referencing seg files, and ".ply" files are playlists.

Codec: 4-bit IMA/DVI ADPCM (MS ADPCM style), high-nibble first, per-channel
independent predictor.  Layout:
    mono   : byte = (sample[i]   in high nibble, sample[i+1] in low nibble)
    stereo : byte = (sample L    in high nibble, sample R   in low nibble)
    initial predictor = 0, initial step index = 0.

Usage:
    python eragon_audio.py <file.seg> <out.wav>
    python eragon_audio.py <file.bnk> <outdir/>
"""

import os
import re
import struct
import sys
import wave

import numpy as np

IMA_INDEX_ADJUST = np.array(
    [-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8], dtype=np.int32
)
IMA_STEP_SIZE = np.array(
    [7,   8,   9,   10,  11,  12,  13,  14,  16,  17,  19,  21,  23,  25,
     28,  31,  34,  37,  41,  45,  50,  55,  60,  66,  73,  80,  88,  97,
     107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371,
     408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282,
     1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660,
     4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442,
     11487, 12635, 13899, 15289, 16824, 18506, 20356, 22395, 24633, 27099,
     29810, 32790], dtype=np.int32
)
MAX_INDEX = len(IMA_STEP_SIZE) - 1


def ima_decode(codes):
    """Decode a 1-D uint8 array of 4-bit codes (0..15 each) to int16 PCM."""
    out = np.empty(len(codes), dtype=np.int32)
    pred = 0
    idx = 0
    codes = codes & 0x0F
    for i in range(len(codes)):
        c = codes[i]
        step = IMA_STEP_SIZE[idx]
        diff = step >> 3
        if c & 1:
            diff += step >> 2
        if c & 2:
            diff += step >> 1
        if c & 4:
            diff += step
        if c & 8:
            pred -= diff
        else:
            pred += diff
        pred = 32767 if pred > 32767 else (-32768 if pred < -32768 else pred)
        idx += int(IMA_INDEX_ADJUST[c])
        idx = 88 if idx > MAX_INDEX else (0 if idx < 0 else idx)
        out[i] = pred
    return out.astype(np.int16)


def read_seg_header(data):
    assert data[:8] == b"seg\x00pc_\x00", "not a .seg file"
    fmt = "<IIIIIIIIIII"
    (v08, file_size, data_size, zero14, sample_rate, samples_per_ch, zero20,
     channels, one28, hdr_size, zero30) = struct.unpack_from(fmt, data, 0x08)
    name = data[0x38:0x40].split(b"\x00")[0].decode("ascii", "replace")
    return {
        "file_size": file_size,
        "data_size": data_size,
        "sample_rate": sample_rate,
        "samples_per_channel": samples_per_ch,
        "channels": channels,
        "name": name,
        "audio_offset": 0x4000,
    }


def decode_seg(data):
    h = read_seg_header(data)
    b = np.frombuffer(data[h["audio_offset"]:h["audio_offset"] + h["data_size"]],
                      dtype=np.uint8)
    hi = (b >> 4) & 0x0F
    lo = b & 0x0F
    if h["channels"] == 1:
        codes = np.empty(2 * len(b), dtype=np.uint8)
        codes[0::2] = hi
        codes[1::2] = lo
        pcm = ima_decode(codes)
        frames = len(codes)
    else:
        left = ima_decode(hi)
        right = ima_decode(lo)
        pcm = np.empty(2 * len(left), dtype=np.int16)
        pcm[0::2] = left
        pcm[1::2] = right
        frames = len(left)
    return h, pcm, frames


def write_wav(path, sample_rate, channels, pcm):
    w = wave.open(path, "wb")
    w.setnchannels(channels)
    w.setsampwidth(2)
    w.setframerate(sample_rate)
    w.writeframes(np.asarray(pcm, dtype=np.int16).tobytes())
    w.close()


def bank_seg_list(bnk_path):
    """Extract the list of referenced seg paths from a .bnk file."""
    with open(bnk_path, "rb") as f:
        data = f.read()
    assert data[:8] == b"bankpc_\x00", "not a .bnk file"
    paths = []
    for m in re.finditer(rb"[A-Za-z0-9_\\-]+\.seg\x00", data):
        p = m.group()[:-1].decode("ascii", "replace")
        paths.append(p.replace("\\", os.sep))
    return paths


def parse_ply(data):
    """Parse a .ply playlist file -> list of (name, label) track records."""
    assert data[:8] == b"playpc_\x00", "not a .ply file"
    tracks = []
    i = 0
    while i < len(data):
        j = data.find(b"\x00", i)
        if j < 0:
            break
        tok = data[i:j].decode("ascii", "replace")
        if tok == "playpc_":
            i = j + 1
            continue
        if len(tok) >= 2 and re.match(r"^[A-Za-z][A-Za-z0-9_]*[0-9][A-Za-z0-9_]*$", tok):
            k = j + 1
            l = data.find(b"\x00", k)
            if l < 0:
                tracks.append((tok, ""))
                break
            label = data[k:l].decode("ascii", "replace")
            tracks.append((tok, label))
            i = l + 1
        else:
            i = j + 1
    return tracks


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    src = args[0]
    dst = args[1] if len(args) > 1 else None

    if src.lower().endswith(".ply"):
        with open(src, "rb") as f:
            data = f.read()
        for name, label in parse_ply(data):
            print(f"{name}  '{label}'")
        return 0

    if src.lower().endswith(".seg"):
        with open(src, "rb") as f:
            data = f.read()
        h, pcm, frames = decode_seg(data)
        if dst is None:
            dst = os.path.splitext(os.path.basename(src))[0] + ".wav"
        write_wav(dst, h["sample_rate"], h["channels"], pcm)
        dur = frames / h["sample_rate"]
        print(f"{os.path.basename(src)}: {h['channels']}ch {h['sample_rate']}Hz "
              f"{frames} frames -> {dur:.2f}s -> {dst}")
        return 0

    if src.lower().endswith(".bnk"):
        segs = bank_seg_list(src)
        if dst is None:
            dst = os.path.splitext(os.path.basename(src))[0] + "_wav"
        os.makedirs(dst, exist_ok=True)
        audio_root = os.path.dirname(src)
        n_ok = 0
        for rel in segs:
            abs_p = os.path.join(audio_root, rel)
            if not os.path.exists(abs_p):
                print(f"  [skip] missing {rel}")
                continue
            with open(abs_p, "rb") as f:
                data = f.read()
            h, pcm, frames = decode_seg(data)
            out_wav = os.path.join(dst, os.path.basename(rel)[:-4] + ".wav")
            write_wav(out_wav, h["sample_rate"], h["channels"], pcm)
            print(f"  {rel}: {h['channels']}ch {h['sample_rate']}Hz "
                  f"{frames / h['sample_rate']:.2f}s -> {out_wav}")
            n_ok += 1
        print(f"Extracted {n_ok}/{len(segs)} segs to {dst}")
        return 0

    print("Unsupported file type (expected .seg or .bnk)")
    return 1


if __name__ == "__main__":
    sys.exit(main())