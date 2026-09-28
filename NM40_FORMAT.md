# Eragon (2006, Stormfront) -- NM40 animated-bone / keyframe bank format spec

Reverse-engineering notes for the `NM40` blocks in `BrCamp.wad` (sibling of
`.pcw`). Each ANIZ skeleton bank is immediately preceded by one NM40 block
which holds the animated-bone index sets and the dense keyframe/pose pool.

All integers little-endian. Offset references marked "(rel)" are relative to
the start of the NM40 block.

---

## 0. NM40 block list (BrCamp.wad)

| NM40 off | ANIZ off | bones | +0x34 | +0x38 | +0x3C | data_off | data_size |
|---------:|---------:|------:|------:|------:|------:|---------:|----------:|
| 0x5000   | 0x7D000  | 86  | 204 | 1740 | 184 | 0x3000 | 0x75000 |
| 0x3FF000 | 0x47B000 | 86  | 204 | 1746 | 184 | 0x3000 | 0x79000 |
| 0x6E5000 | 0x781000 | 97  | 204 | 1447 | 184 | 0x6000 | 0x96000 |
| 0x921000 | 0x93D000 | 59  | 208 | 541  | 184 | 0x3000 | 0x19000 |
| 0xA7C000 | 0xA93000 | 59  | 212 | 468  | 184 | 0x2000 | 0x15000 |
| 0xBB9000 | 0xBD5000 | 59  | 204 | 538  | 184 | 0x3000 | 0x19000 |
| 0xCF8000 | 0xD0F000 | 59  | 208 | 464  | 184 | 0x2000 | 0x15000 |

+0x3C is a constant 184 across all 7 banks. `data_off` is where the body
begins; `data_size` extends to exactly the end of the NM40 block (= next ANIZ
block offset), so the body fills the remainder of the block.

## 1. NM40 header (rel offsets)

| off | field | meaning |
|----:|-------|---------|
| 0x00 | magic | `"NM40"` (0x30344D4E) |
| 0x04 | version | 2 |
| 0x08 | u16, u16 | (75, 29) Eragon; (92,48) Saphira; etc |
| 0x0C..0x18 | 4x float 1.0 | identity scalars |
| 0x1C | float | 3.0 |
| 0x20 | u32 | 0x00410001 |
| 0x24 | u32 | 0x00050004 |
| 0x28 | u32 | data_off (0x3000) |
| 0x2C | u32 | data_size |
| 0x30 | u32 | 64 |
| 0x34 | u32 | 204/208/212 (varies) |
| 0x38 | u32 | 1740/1447/541/... (keyframe/pose count, varies) |
| 0x3C | u32 | 184 (constant) |
| 0x40..0x58 | u32 | small consts |
| 0x68 | u32 | 0x00202000 |
| 0x70 | u32 | 0x00002010 |
| 0x9C | u32 | 0x00102000 |
| 0xA4 | u32 | 0x00002080 |
| 0xB8..0xCC | 6 x u16 pair | tree / group counts |
| 0xCC..0xE8 | 4 x (u16pair, u32 offset) | pointers to group records |
| 0xEC.. | 3+ x (u32,u32,u32,u32) | group records `{4, N, start, end}` |

## 2. Group records -- animated-bone index sets

The header contains a chain of `{count, N, start, end}` records, each u32.
`count` is 4 in all observed cases; `start`/`end` are rel byte offsets (within
the NM40 header region) into a byte array; `N == end - start` entries.

Each such record describes one **animated-bone set**: the `N` bytes from
`start..end` are bone indices (one byte per bone) used by a given animation
layer (e.g. sword poses vs. bow poses vs. idle).

Eragon bank records (rel offsets):

| record @ | N | bytes span | bone list |
|---------:|--:|-----------|-----------|
| 0xEC  | 22 | 0x11C-0x132 | 0,1,2,33,34,35,36,37,38,41,42,43,44,47,67,68,69,70,71,72,73,74 |
| 0x1E9 | 12 | 0x1F9-0x205 | 3,6,7,8,9,20,23,24,25,26,27,28 |
| 0x235 | 21 | 0x245-0x25A | 3,6,7,10,11,13,14,15,16,17,18,19,20,21,22,23,24,25,26,29,30 |
| 0x28A | 18 | 0x29A-0x2AC | 7,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26 |

## 3. Charted relationships (confirmed)

- ANIM clip ch=4 values index a per-bone keyframe/pose slot in the NM40 pool.
  Values cluster per bone (e.g. Eragon bone 4 always -> 3 in 37 clips; bone 18
  -> {128,224,226,227,232,289,290}; bone 11/13 -> {112..130}); different bones
  have different value ranges because each bones animates a different set of
  NM40 pose slots.
- Bone 1 (`4294967295` = -1) marks a chain end / non-animated bone.
- `value = 0x43xxxxxx` on some bones (e.g. bone 46 -> 0x43310000 = 136.0f)
  carries an inline float (a constant offset/parameter), same idea as ch=8.

## 4. Next steps (keyframe payload decode)

1. Enumerate ALL `{4,N,start,end}` group records across the whole header
   (0x0B8..data_off) for each bank; this yields the full bone-set table.
2. Determine the mapping from ch=4 value to an offset within the **body**
   (data_off..data_off+data_size). The group records may contain or point to
   per-bone keyframe counts/offsets; expected payload per pose = position
   (12B) + quaternion (16B) `= 28B` or a `(float rot, float scale)` scheme.
3. Correlate with the binary tree at body offset 0x0000 (u16 (parent,child)
   edges; root ~ bone 41) observed to be *inside* the body start.
4. Convert values through body offsets to extract the 86-bone pose, then bind
   to the HIER bind matrices (M1/M1^-1/M3 already decoded, see anim_report)
   and to the ANIM timing at clip `+0x30+8`.

## 5. Body node-graph model (2026-09 probe, Eragon bank)

- The body (`data_off..+data_size`) starts with a **pose-synthesis graph** of
  4-byte nodes `(u16 childA, u16 childB)`, i.e. stride 4 bytes per node.
- ANIM clip ch=4 `value` is a **node id**: `walk(value)` (following child
  refs) visits a subgraph that is *closed* within nodes `0..value`
  (children always < parent; the DAG is topologically ordered). E.g.
  walk(112) -> 63 nodes, walk(232) -> 70, walk(289) -> 45, all with max id == value.
- Nodes `0..~180` are the *leaf floor*: nodes 0..399 only reference children
  `<= 180`, i.e. the clip-reachable subgraph for values `<=290` uses the
  region `0..~180` as atomic leaves. Sentinel `0xFFFC` appears as a child id
  (leaf marker); plain 0 also occurs frequently (1089x across nodes 0..2000).
- Nodes `>= ~1800` contain *different* references: children up to ~16k
  (e.g. 14649, 16256, 12336 referenced by hundreds of nodes). These big ids
  are a **separate index space** (pose-library / per-anim blend data) that
  clip values `<=290` NEVER reach -> irrelevant for single-clip decode.
- Dense float pool: an ~96-record run of unit-norm quaternions (hit ratio
  10.6% vs 5.5% baseline) exists at **stride 52 floats = 208 bytes**, byte
  offset `~0x30240` (rel body) for the Eragon bank. A 208-byte stride also
  shows a 24-record run at rel byte `~0x1E0C0`. So pose records are **208 B**
  (52 floats): first 16 B often a unit quat. BUT records are NOT linear by
  clip value: `body[value*208]` is zeros for value 232 (use a lookup table,
  not value*208).
- No dense quaternion "brick wall" at 4..32B strides anywhere in the body
  (max run 2-3) -- pose data is sparse / interleaved with graph, not one
  contiguous pose array.

## 6. HIER bind-matrix region (Eragon, 86 bones)

- HIER header: `(9?, bone_count, bind_off=+0x40, parent_off=+0x40C0,
  skel_off=+0x4118, +0x46C4?)`. `0x40..0x40C0` spans 0x4080 = 86 * 192 B.
- Early probes read the 192 B per bone as 4 x 3x4 (or 3 x 4x4) matrices;
  bones 0..7 indeed start with identity/moderate values, but bones 8+ contain
  **garbage / NaN / 1e22 magnitudes** -> records are NOT a dense uniform 192 B
  array; per-bone entries vary in layout (only some bones carry real data).
- `parent_off (+0x40C0)` region starts with ASCII `"skel\0"` cuboid, NOT a
  parent-courier array; simple `u8 parent[86]` / `u16 parent[86]` scans near
  the block find only all-zero runs -> **parent array is not stored linearly**;
  derive hierarchy from the matrices (parent[k] = argmin_b |inv(W_b)*W_k|
  translation) once the real bind layout is isolated.

## 6a. HIER bind matrices: rotations only, positions live in NM40

- Confirmed all three 4x4 slots (floats 0..15, 16..31, 32..47) of every bone
  record carry **zero translation** (m[3]=m[7]=m[11]=0 for bones 0..9). The
  192-B/bone data is: orientation (rest joint rotations) + extra fields, NOT
  world bind matrices. Another 192-B-like block yields angle values
  (`-60..60, -70, -90..90, -30..30, 70, 0.0025 ...`) = **joint limit**
  data, followed by nested offset tables (`9c a4 ac b4 0 0 bc c4 dc 0 e4 0 ec
  f4...`) in the `skel` block.
- Consequence: skeleton rest POSITIONS are not in HIER. They come from the
  NM40 pose pool (the clip-ch4 graphs). => **NM40 keyframe decode is the
  bottleneck for BOTH body rest pose and animation.**

## 6b. NM40 header tagged sub-blocks (0x130..) discovered

- Header is not one flat table: it contains ASCII-tagged sub-blocks, e.g.
  at rel 0x130: bytes `IJPC` + `RD` + u16, then `0x34(52)`-count tables,
  values `0x34=52, 0x0DCE=3534, 0x303=771, 0x3000, 0x4BA0=19360` (these match
  the "floats" seen in earlier builds - they are small u32 offset tables);
  at rel 0x170: real `PCRD` tag + u16 version=2 + `0x34=52`, `0x0AE3=2787`,
  `0x027A=634`, `0xE840=59456`, `0xFE10=65040`. Between them, more bone
  lists (group #5: 26 bones / #6: 52+).
- Interpretation: each such tagged block = a layer (like the 5 pairs at
  0xB8..) with per-bone "slot->pool record" table. A `Block Tag` = II/AI etc.
- Region 0xB8..0x130 is a pure u16-pair sequence (NOT ascii-tagged), so a
  uniform tag-walk is wrong; blocks sit at fixed offsets.

## 7. BSH / BSX are cinematics, not character skins

- The 4 `BSH` blocks in BrCamp.wad are 28-byte stubs referencing `cine\*.bsx`
  (e.g. `B2C05.bsx`), `0x10.data_off` + `0x14.data_size`. The `bsx` blobs are
  `brxb`-magic cutscene resources (1380..24 KB). `.ply` in `audio\` = audio
  playlists. => Skinned character meshes are NOT in the wad's BSH; they live
  elsewhere (`.seg`? global wads? unextracted resource).

## 8. Where are the character MESHES? (2026-09 survey)

- BrCamp.wad resources by tag: adat(460) + PCIM/PCPB textures + DBDB(22,
  script/actor strings incl. full anim lists `EragonWalkSword`,
  `MurtaghGetHit*`, `UrgalBerserker*`, `SoldierGrunt*`, `DurzaBeast*`) +
  TBLB(9) + tags(`\xac\x00\x00\xac`=AI state machines AI_DECISION/GETUP/
  IDLE/BREAK...) + NM40(7) + aniz(7) + BSH(4) + brxb(3).
- No SKN/MESH/GEO resource tag exists in any world wad; `shell.wad` only has
  textures + DBDB. Hence skinned meshes are either (a) embedded inside NM40
  body (the `(u16 boneIdx, u16 Q8.8 weight)`-looking composites, `0x3333=
  51.2, 0x3F80=63.5, 0x1515=21.1, 0x2424, 0x2727, 0x3939` are NOT floats and
  NOT node ids; hi byte 0x15/0x24/0x27/0x33/0x39/0x3F <= 63 bone-like), or
  (b) runtime-generated "sim mesh" (strings `sauSimMeshInit`, `ClSimMeshObj`
  in DBDB) from the pose graphs. A u8 (bone,weight) 4x4 signature scan for
  sum255 found NO hits across BrCamp.wad.
- The `\xac\x00\x00\xac` resources are animation **state-machine definitions**
  (u32 offset tables + ASCII `AI_DECISION`, `GETUP`, `IDLE`, `BREAK`,
  `CONTINUE`, `INITIAL`, `READY`, `DESCEND`, `DONE`, `INP_FAR...`), NOT meshes.
- `DBDB` = per-level database: numeric tables (floats 1.0/-1.0), script
  strings, actor traps (Torch*, UrgGrunt*, Gate003*...), audio file refs
  (`audio\B2VOX.bnk`).

## 9. Header PCRD blocks + parent array (Eragon bank, rel offsets)

- Region 0x170..0x280 holds several tagged sub-blocks. Layout of one PCRD
  block discovered: `"PCRD"`, u32 ver=2, u32 c1, u32 c2, u32 c3, u32 anchor,
  u32 end. Examples:
  - @0x170: c1=52(=0x34), c2=0x0AE3=2787, c3=0x027A=634,
    anchor=0x0E840?, end=0x0FE10? (these c-values may be per-layer counts)
  - @0x2DC..: 21 blocks, each `c1=12, c2=4467, c3=826, a1=0x37FF0 (fixed),
    a2 = 0x44AA8, 0x47160, 0x49818, 0x4BED0, ... stepping 0x26B8 = 9912 B`.
- `a1=0x37FF0` (constant) = start of a data sub-range inside the body where
  each successive block's `a2` points 0x26B8 further. Data at `body+0x37FF0`
  reads as mixed floats (-0.5636, -0.0569, 0.0595, 0.4274, 0.0, 0.7521,
  0.2479, ...) = plausible normalized rotation/weight values.
- **Parent array** for the node graph: contiguous u16 run at rel **0x6DE**
  (up to 842 entries) with values `0,0,1,2,3,4,2,6,7,8,7,6,4,7,13,14,14,13,
  1,18,4,6,5,8, ...` (parent[k] < k, topological) => the per-node parent
  skeleton of the pose graph; the "edges" in the body (`(u16,u16)` node
  refs) then likely pair node-to-node-links, not bones.
- Empirical map searches FAILED: no header base H such that `H+V*S` (for clip
  value V, S in {2,4,8,184,204,208,212}) or `u16(H+V*2)*S` / `u32(H+V*4)`
  lands in unit-quaternion pool records for all clip values. So the
  `value -> pool record` mapping is via the 0x2DC-family pointer
  anchors (a1/a2 per block), not a flat header table.
- `hdr 0x08` per bank differs: (75,29) Eragon, (75,28) Murtagh, (92,48)
  Saphira, (46,20)/(45,18)/(48,34)/(47,34) Urgals; 0x38 = pool count
  (1740/1746/1447/541/468/538/464). PCRD-block TOC differs per bank (only
  Eragon bank shows the 21-block family at 0x2DC; others use different
  offsets/layouts).

## 10. Pose pool: 208-byte records, run structure (Eragon bank)

- Pool records are 208 B (52 floats) @ stride 0xD0. Longest consecutive
  unit-quaternion (first-4-floats) runs @ stride 208, absolute/rel-body:
  - n=94 @ 0x30414, n=71 @ 0x22280, n=60 @ 0x37660, n=54 @ 0x3CE20,
    n=25 @ 0x40698, n=23 @ 0x3B898.
- Record header floats (the run at 0x30414):
  `f[0..3] = (0, 1, 0, 0)` constant head across the whole run,
  `f[4..7] = (0, ~-0.254, ~-0.099, ~5.5)` quasi-constant,
  `f[8..11] = varying quaternion-ish values`, f[12..] = rest.
  => records are NOT plain bone transforms; they carry a fixed marker head
  + near-constant pair + one varying quaternion per record = a KEYFRAME /
  tangent / spline-entry table, not a rest skeleton.
- No identity-quat records (0 identity / 13 checked) -> rest pose is NOT in
  these 208-B records as identity blocks; it must be derived from another
  layer (rotate chains via parent array, or the 192-B hier quats).
- The PCRD `a2` anchors (0x44AA8..0x75108 stepping 0x26B8) carve body data
  into 21 chunks of 9912 B starting at a1=0x37FF0 (chunk size constant).
  The long quat runs sit just BEFORE chunk boundaries, so a chunk probably
  = one animation's pose table. Mapping clip (bone,value) -> exact record
  within a chunk is NOT a flat header table; the c2=4467/c3=826 block
  fields likely encode it (uncharted).

## 11. Value->record map is NOT flat (empirical, negative)

- Exhaustive scans for base H such that `H + V*S` (S in {2,4,8,184,204,208,
  212}), or `u32(H+V*4)`, or `u16(H+V*2)*S`, consistently yields unit-quat
  record for every clip value V: 0 candidates. => hard bound set: the map
  lives inside the PCRD/chunk structures (per-chunk key tables), not as a
  plain value-indexed array in the header. NOTE: this also invalidates the
  earlier "body[value*4] node" shortcut as the ONLY indirection; the node
  graph at body[0..] indexes nodes, and node ids map to pool entries via
  the chunk tables.

## 12. Character-mesh hunt: exhaustive negative survey (2026-09)

Goal: find Eragon/Murtagh/Saphira/Urgal/Soldier skinned triangle meshes.
Results — ALL negative:
- Game directory has NO loose mesh files (no .seg/.msh/.cgt/.xsiv etc.):
  only cine\*.brx/.bsx/.bsh (cinematics), fmv\*.bik (videos), wad\* +
  worlds\*.pcw/.wad.
- .pcw = world scene containers. PCRD-tagged mesh objects only in zoned
  static geometry (world terrain) — converter already extracts them.
  DzFight.pcw = the Eragon-vs-character fight world has **ZERO** PCRD
  markers and a single 'sector1' zone: the characters are NOT stored as
  world objects, they are layered in at runtime. ~21 ASCII strings total.
- WAD resource census (site per BrCamp.wad): NM40(7), aniz(7), PCIM(31) +
  PCPB(33) textures, DBDB(22) script/StringDB, TBLB(9, 1.8-5.4 KB),
  `\xac\x00\x00\xac`(42) AI state machines, adat(460, 1-88 KB), brxb(3),
  BSH(4). No mesh/skin resource tag in ANY of the 19 wads.
- adat (likely "actor data"): header `adat`, 3, <size>, 0, <0x00Ybbbb>,
  <size2>, 0x100, ... Sizes 980..88356. No vertex-float arrays found;
  contents read as curve/id tables, not triangles.
- Full-wad float-vertex detector (stride 24..64, clamped-magnitude triples,
  runs >= 25): only unit-vector-like runs (0..±1, i.e. normal/dir lists or
  DDS noise), no position clouds.
- u16 weight-stream runs (all hi < 86) at rel body offsets +0x25bfa(n=4731),
  +0x34fd2(4487), +0x0(3536), +0x1b4ae(3329), +0xb832(2799), +0x14ebe(2089),
  +0x3a3a9(1111): histograms show hi-bytes ONLY in {0,1} and flat lo-bytes =>
  NOT skinned-vertex weights.
- DBDB contains the strings `sauSimMeshInit` / `ClSimMeshObj` => the engine
  builds character bodies as a runtime "simulation mesh" driven by the NM40
  pose graphs.

Conclusion: CHARACTER MESHES ARE NOT STORED. They are reconstructed at
runtime from the NM40 pose pool (208-B records + node graphs + parent array
+ chunk key tables). Vertex positions/weights must be derived from the
decoded pool. => To deliver 'models with animations' for Unity, the NM40
decoder (the pose-pool key tables of §9-11) is the required first milestone
for BOTH rest skeleton and usable animation, and the pool records will also
provide the skinned vertex positions for the sim-mesh.
