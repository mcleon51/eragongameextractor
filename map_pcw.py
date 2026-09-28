#!/usr/bin/env python3
"""Map .pcw geometry: locate candidate vertex/index buffers.

Heuristic scan over the meta+geometry region for:
  - runs of float triplets with sane magnitude (vertices)
  - following/adjacent uint16/uint32 index buffers with values < nvtc
Prints candidate blocks, saved to a JSON for further analysis.
"""
import re, struct, json, sys, os

REAL_RANGE = (-3.5e4, 3.5e4)


def find_vertex_runs(data, lo, hi):
    """Return [(start, nbytes, stats)] of plausible vertex clouds (12B stride)."""
    out = []
    i = lo
    n = len(data)
    step = 12
    while i + 12 <= hi:
        x, y, z = struct.unpack_from('<fff', data, i)
        if all(v != 0 and REAL_RANGE[0] < v < REAL_RANGE[1] for v in (x, y, z)):
            # extend run
            j = i
            cnt = 0
            while j + step <= hi:
                x, y, z = struct.unpack_from('<fff', data, j)
                if not (all(REAL_RANGE[0] < v < REAL_RANGE[1] for v in (x, y, z))):
                    break
                cnt += 1
                j += step
            if cnt >= 4:
                out.append((i, j, cnt))
            i = j
        else:
            i += 4
    return out


def main(pcw_path, out_json=None):
    data = open(pcw_path, 'rb').read()
    print('file size', hex(len(data)))
    # geometry region: skip header 0x1000, before textures (~0x2af090 for BrCamp)
    # find textures by scan to set end
    ends = []
    for m in re.finditer(b'DDS ', data):
        p = m.start()
        if p > 0x10000 and p + 128 < len(data):
            w, h = struct.unpack_from('<II', data, p + 12)
            if 0 < w <= 8192 and 0 < h <= 8192:
                ends.append((p, w, h))
    # first big DDS cluster
    ends.sort()
    tex_start = ends[0][0] if ends else len(data)
    print('texture region starts ~', hex(tex_start), 'n tex-likes', len(ends))
    lo, hi = 0x1000, tex_start
    runs = find_vertex_runs(data, lo, hi)
    print('vertex-cloud candidates:', len(runs))
    # collapse / report top large ones
    runs = [r for r in runs if r[2] >= 50]
    runs.sort(key=lambda r: -r[2])
    print('%-12s %-12s %-8s' % ('start', 'end', 'verts'))
    for s, e, c in runs[:40]:
        print('0x%-10x 0x%-10x %-8d' % (s, e, c))
    if out_json:
        json.dump({'tex_start': tex_start, 'runs': [(s, e, c) for s, e, c in runs]},
                  open(out_json, 'w'))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)