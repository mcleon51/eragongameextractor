# Eragon (2006) Game Extractor

Reverse-engineered asset extractor for **Eragon** (2006, PC, Stormfront Studios /
Sierra, `R.G. Element Arts` retail build). Extracts textures, world geometry,
audio, cinematics and scripts from the game's proprietary containers, and
converts world geometry to **Collada (.dae)** / **glTF 2.0** for import into
Unity and other DCC tools.

All parsing is implemented in pure Python 3 (numpy only for audio decoding and
bulk byte vectors) based on manually reverse-engineered format specs — see the
`*.md` format documents in this repository.

---

## Supported formats

| Format | Magic | Description | Scripts |
|--------|-------|-------------|---------|
| `.wad` | `wad\0pc\0\0` | Textures (`PCIM`+`DDS`), animation banks, scripts, AI state machines | `eragon_extractor.py`, `eragon_processor.py`, `level_parser.py` |
| `.pcw` | `PCWB` | World geometry + embedded BGRA DDS textures + zone directories | `converter.py`, `split_pcw.py`, `pcw_mesh.py`, `map_pcw.py` |
| `.seg` | `seg\0pc_\0` | IMA/DVI-ADPCM audio stream (the only place sound data lives) | `eragon_audio.py`, `eragon_extractor.py` |
| `.bnk` | `bankpc_\0` | Audio bank mapping sound-event names → `.seg` paths | `eragon_audio.py` |
| `.ply` | `playpc_\0` | Music/ambience playlists | `eragon_audio.py` |
| `.brx` / `.bsh` | `brxb` / `BSH\0` | Cinematic scene scripts | `eragon_extractor.py` |
| `.bik` | `BINK` | Full-motion video (standard Bink) | passthrough copy |

### Reverse-engineered sub-formats

- **`NM40`** — animated-bone / keyframe pose banks (skeleton animation, used by
  `ANIZ`/`aniz` clips). 208-byte pose pool + node graphs + PCRD chunk tables.
  See [`NM40_FORMAT.md`](NM40_FORMAT.md).
- **`DBDB`** — per-level databases (script strings, actor traps, anim lists).
- **`PCIM`** — texture reference descriptors / inline 193-byte containers.
- **`PCWB` header** — world partition layout, zone directory, counts.
  See [`SPEC.md`](SPEC.md).
- **`PCRD`** — zoned triangle meshes in world geometry (position/normal/uv/color).

> **Key researched fact:** character meshes (Eragon, Saphira, Urgals, ...) are
> **not stored** on disk — the engine rebuilds them at runtime as a
> "simulation mesh" (`sauSimMeshInit` / `ClSimMeshObj`) driven by the NM40 pose
> pool + node graphs. Verified by exhaustive negative survey of all 19 wads
> (see [`NM40_FORMAT.md`](NM40_FORMAT.md), §8–§12).

---

## Requirements

- Python 3.8+
- [`numpy`](https://pypi.org/project/numpy/) — audio decode + vectorized byte work
  ```
  pip install numpy
  ```
- No other dependencies.

---

## Quick start

### Full extraction (everything → output tree)

```bat
python eragon_extractor.py "C:\Program Files (x86)\R.G. Element Arts\Eragon" output/
```

The complete extractor handles every container, preserves the in-game folder
layout and writes: `.dds` textures, `.wav` decoded audio, `.brx`/`.bsh`
cinematics, `.bik` videos, scripts and geometry data.

### Processor (individual files, mirrors in-game paths)

```bat
python eragon_processor.py BrCamp.wad output/
python eragon_processor.py B1C00.brx output/
```

### World geometry → Collada / glTF

```bat
python converter.py "C:\Program Files (x86)\R.G. Element Arts\Eragon\worlds\BrCamp.pcw" --format dae
python converter.py BrCamp.pcw --outdir out --format gltf
python converter.py BrCamp.pcw --materials materials.BrCamp.json   # assign textures per model
```

World geometry reads zone `PCRD` triangle meshes, deduplicates identical
geometry into models and writes embedded BGRA8 DDS textures. Scenes are Z-up
turned Y-up for Unity. Unity 2017 imports `.dae` natively.

### Audio tools

```bat
python eragon_audio.py eB1i007a.seg out.wav       # decode one stream
python eragon_audio.py B1VOX.bnk  outdir\         # decode every referenced .seg
python eragon_audio.py SH1_M_01.ply               # list playlist tracks
```

### Low-level exploration / verification

```bat
python split_pcw.py "worlds\BrCamp.pcw" --outdir out   # split header/geometry/textures, dump DDS
python level_parser.py data/level.wad output/          # parse level data
python make_map_svg.py BrCamp.pcw map.svg              # world map preview
```

The `probe_*.py`, `explore_*.py`, `verify_*.py`, `nm40_parse_blocks.py`,
`make_map_svg.py`, `map_pcw.py`, `pcw_mesh.py` scripts are iterative research
tools used while reverse-engineering the formats. Their output transcripts
(`*_report.txt`, `*_transcript.txt`, `*.json`, `*.csv`) document the findings
summarized in the format specs.

---

## Documentation

- [**FORMAT.md**](FORMAT.md) — audio containers (`.seg`/`.bnk`/`.ply`) and the
  IMA/DVI ADPCM codec (packing, step tables, validation).
- [**SPEC.md**](SPEC.md) — `.pcw` world archive: header layout, zone directory,
  `PCIM` descriptors, embedded DDS textures, `.pcw`/`.wad` relationship.
- [**NM40_FORMAT.md**](NM40_FORMAT.md) — `NM40` animated-bone/keyframe banks:
  headers, group records, pose pool, node graphs, PCRD chunk tables, bind
  matrices, and the conclusion that character meshes are runtime-generated.

---

## Project layout

```
eragon_extractor.py    — complete all-format extractor (wad/pcw/audio/cine/bik)
eragon_processor.py    — per-file extraction preserving in-game folder layout
eragon_audio.py        — .seg/.bnk/.ply parsing + IMA ADPCM decoder + WAV writer
eragon_gui.py          — GUI front-end for the processor pipeline
converter.py             — .pcw world geometry → Collada / glTF
level_parser.py          — level data (.wad) parser
split_pcw.py             — .pcw section splitter + DDS dumper
pcw_mesh.py, map_pcw.py, make_map_svg.py — geometry helpers / map preview
anim_parser.py, skeleton_parser.py, script_parser.py — animation/skeleton/script parsing
nm40_parse_blocks.py, explore_*.py, probe_*.py, verify_*.py — format research tooling
```

---

## Motivation

This project is a **research-only** reverse-engineering effort. It exists to
understand and document how Eragon's proprietary formats work and to make the
game's data inspectable and convertible into modern tools. It contains no
copyrighted game content — only parsers and format documentation. Use it on
files you own (e.g. your own game installation).

---

## License

Research / educational use. No game assets are included.