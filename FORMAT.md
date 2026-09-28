# Eragon (2006, Stormfront Studios) — Audio Container & Codec Format Spec

Reverse-engineered from the PC retail DVD build (`R.G. Element Arts` release).
All files live in `...\Eragon\audio\`. Sample data verified against 339 `.seg`,
99 `.bnk`, and 36 `.ply` files in the installation.

Three container types share the 8-byte magic scheme `<name>0x00<abbrev>_0x00`:

| ext | magic      | contents                                  |
|-----|------------|-------------------------------------------|
| .seg| `seg\x00pc_\x00` | the PCM/ADPCM audio stream (real sound data) |
| .bnk| `bankpc_\x00` | bank of *named references* to `.seg` files; contains no sound data |
| .ply| `playpc_\x00` | music/ambience playlist mapping names to banks; no sound data |

> Key fact: **sound data exists only inside `.seg` files.** `.bnk` files map
> sound-event names to relative `.seg` paths; `.ply` files select tracks.

## 1. Codec — Microsoft 4-bit IMA/DVI ADPCM (wave_format `0x0011`)

- Per-channel predictor `pred`, step index `idx` (0..88), standard tables:
  - `index_adjust = -1,-1,-1,-1, 2,4,6,8, -1,-1,-1,-1, 2,4,6,8`
  - `step_size[n]` = standard 89-entry IMA table (7,8,9,10,11,12,13,14,16,17,
    19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,88,97,107,118,130,143,157,
    173,190,209,230,253,279,307,337,371,408,449,494,544,598,658,724,796,876,963,
    1060,1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,3660,4026,
    4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,12635,13899,15289,
    16824,18506,20356,22395,24633,27099,29810,32790)
- Simulate per 4-bit code `c`:
  ```
  step = step_size[idx]
  delta = (step>>3)
  if c&1: delta += step>>2
  if c&2: delta += step>>1
  if c&4: delta += step
  pred += delta if c&8 else -delta
  pred = clamp(pred, -32768, 32767)
  idx  = clamp(idx + index_adjust[c], 0, 88)
  ```
- **Initial state per channel: predictor = 0, step index = 0.**
- **No block headers / resync points** in the stream (probed 256..4096; all
  339 files behave as one continuous stream).
- **Packing (verified empirically, all 339 segs):**
  - *mono*  : byte = sample[i] in high nibble, sample[i+1] in low nibble
             (2 samples/byte, big-endian sample order).
  - *stereo*: byte = channel L in high nibble, channel R in low nibble
             (1 sample/ch per byte, interleaved).
- Sample rates seen: 27000 Hz (voices/SFX, 5073 files), 44100 Hz (dialogue/
  music), 32000 Hz (some SFX). Stereo at 27000 → each channel 27000 Hz.

## 2. `.seg` stream file

Header is a fixed 0x4000-byte page; the audio stream starts at **offset 0x4000**
(mono) and is `data_size` bytes long.

```
off   size  field
0x00   8    magic  "seg\0pc_\0"
0x08   4    u32  always 2 (version)
0x0C   4    u32  total file size (bytes)  == actual file size
0x10   4    u32  compressed audio data size (bytes)  [read this many from 0x4000]
0x14   4    u32  0
0x18   4    u32  sample rate (Hz): 27000 / 32000 / 44100
0x1C   4    u32  samples per channel (~data_size for stereo, ~2*data_size mono;
                 occasionally 1..2 less — ignorable rounding)
0x20   4    u32  0
0x24   4    u32  channels: 1 or 2
0x28   4    u32  1
0x2C   4    u32  0x78 (constant 120)
0x30..0x37    zeros
0x38   8    char[8]  ASCII clip name, NUL-padded (e.g. "eB1i007a",
                    "AUDIO_BA" for cutscene banks)
0x40..0x77   zeros
0x78   4    u32  per-file flag; correlates with rate-quality profile:
                 mostly 99 (27k), 100/10/110 (44.1k), 110 (32k). Not needed
                 for decode. Enumerated via 0x18/0x78 across all files:
                 rate 27000->99 (5073) | 44100->100(350)/10(168)/99(32)/110(10)
                 | 32000->110(74)/100(2)
0x7C   4    u32  channels (duplicate of 0x24)
0x80..0x3FFF  zero padding
0x4000  ...  IMA ADPCM stream, data_size bytes (see §1)
```

## 3. `.bnk` sound bank

Header:
```
0x00  char[8] "bankpc_\0"
0x08  u32 version (1)
0x0C  u32 count / header-size hint (varies)
0x10  u32 total file size
...
0x60  char[] bank display name, NUL-padded (e.g. "AUDIO_BANK_B1VOX")
```
Contents (three overlapping tables near the end of the bank):
- **Event-name string table** (~0x3000..0x3D00): NUL-terminated sound-event
  names like `AUDIO_B1VOX_EB1I007A`.
- **Lookup record table** (~0x3D00..0x4000): fixed-size records mapping names
  to references, with `u32` fields incl. string offsets.
- **Seg-reference table** (~0x4000..EOF): repeated 64-byte entries:
  `"seg\0"` tag + 0x3C bytes of padding + NUL-terminated relative path, e.g.
  `Eragon\eB1i007A.seg` (backslashes). Entry count == header's reference count
  (e.g. 0x7F = 127 for B1VOX). Paths are relative to the `audio\` root.

**Extraction = decode every referenced `.seg`.**

Counts: B1VOX.bnk 127 refs → 81 distinct seg files present in the tree (some
paths referenced but absent, e.g. missing character lines).

## 4. `.ply` playlist

Header:
```
0x00  char[8] "playpc_\0"
0x08  u32 version (4)
0x0C  u32 total file size (== file size)
0x10  u32 entry (track) count N
0x14  12*N  record table: each = { u32 track-offset; u32 str-or-off; u32 flag }
```
- Track records are variable-length parameter blobs: 32-bit floats (volume/pan/
  filter coeffs), `u32` counts, constant `1000`, flags, and per-track `u32`
  offsets into a trailing packed string blob of `"sound-name\0UI-label\0"` pairs
  (e.g. `SH1_M_01\0Title\0`).
- Playlist linkage uses `0xFFFFFFFF` markers between records; float params like
  `0xC0A00000` (= -5.0) appear as volume/gain constants.
- No audio data; a track name (e.g. `SH1_M_01`) resolves through the matching
  bank. Not needed for audio extraction.

## 5. Implementation

`eragon_audio.py` (this repo) implements §1–§4:

- `imа_decode(codes)` — 4-bit IMA decoder (pure Python, vector-buildable).
- `decode_seg(data)` → header + interleaved int16 PCM.
- `write_wav(path, rate, channels, pcm)` — writes standard PCM WAV.
- `bank_seg_list(bnk)` — regex-scans the 64-byte ref entries for `*.seg` paths.
- `parse_ply(data)` — lists `(track-name, UI-label)`.

CLI:
```
python eragon_audio.py clip.seg out.wav
python eragon_audio.py bank.bnk  outdir\      # decodes every referenced seg
python eragon_audio.py playlist.ply           # lists tracks
```

## 6. Validation notes

- Codec identified as IMA/DVI ADPCM (not OKI or Yamaha): OKI/Yamaha step tables
  produced 1.5–3× louder, clipped output (RMS ratio, saturation rate).
- Mono high-nibble-first: 0 samples at saturation across 5073 voice/SFX files;
  low-first clips on ~0.2-0.7% of samples with higher RMS.
- Stereo (hi = L, lo = R): both channels decode with RMS≈13% FS, ZCR≈0.19,
  spectral energy concentrated below 5 kHz (speech-consistent), L/R energy equal
  — consistent with interleaved stereo, not planar buffers.
- Decoded durations match header expectations: B1C05.seg 9.99 s; eB1i007a.seg
  3.33 s; eXXi138a.seg 0.83 s. Envelope shows speech-like syllable structure.