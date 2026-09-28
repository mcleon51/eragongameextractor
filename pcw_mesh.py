#!/usr/bin/env python3
"""Extract zone meshes from Eragon .pcw files into .obj files.

Vertex format: 24 bytes
  0: position (3x float32)
 12: packed color (uint32, ARGB with 0xFF alpha)
 16: uv (2x float32)

PCRD block layout:
  +0x00: magic 'PCRD'
  +0x04: version (2)
  +0x08: header size (24)
  +0x0c: index count (uint32)
  +0x10: vertex count (uint32)
  +0x14: index data file offset (uint32)
  +0x18: vertex data file offset (uint32)

Triangle strip indices (uint16).
"""
import struct
import re
import os
import sys


def read_zones(data):
    zone_dir_off = struct.unpack_from('<I', data, 0x60)[0]
    zone_offsets = []
    for i in range(20):
        v = struct.unpack_from('<I', data, zone_dir_off + i * 4)[0]
        if v == 0:
            break
        zone_offsets.append(v)

    zones = []
    for zoff in zone_offsets:
        name = data[zoff:zoff + 16].split(b'\x00')[0].decode('ascii', errors='replace')
        bmin = struct.unpack_from('<3f', data, zoff + 16)
        bmax = struct.unpack_from('<3f', data, zoff + 32)
        f60 = struct.unpack_from('<I', data, zoff + 0x60)[0]
        f64 = struct.unpack_from('<I', data, zoff + 0x64)[0]
        f68 = struct.unpack_from('<I', data, zoff + 0x68)[0]
        f6c = struct.unpack_from('<I', data, zoff + 0x6c)[0]
        f70 = struct.unpack_from('<I', data, zoff + 0x70)[0]
        zones.append({
            'name': name,
            'bmin': bmin,
            'bmax': bmax,
            'sub_obj_off': f60,
            'sub_obj_count': struct.unpack_from('<I', data, zoff + 0x44)[0],
            'f68': f68,
            'f6c': f6c,
            'f70': f70,
        })
    return zones


def read_pcrds(data):
    pcrd_offsets = [m.start() for m in re.finditer(b'PCRD', data)]
    pcrds = []
    for off in pcrd_offsets:
        if data[off + 4:off + 8] != b'\x02\x00\x00\x00':
            continue
        idx_count = struct.unpack_from('<I', data, off + 0x0c)[0]
        vtx_count = struct.unpack_from('<I', data, off + 0x10)[0]
        idx_off = struct.unpack_from('<I', data, off + 0x14)[0]
        vtx_off = struct.unpack_from('<I', data, off + 0x18)[0]
        if idx_count > 100000 or vtx_count > 100000:
            continue
        if vtx_off + vtx_count * 24 > len(data):
            continue
        if idx_off + idx_count * 2 > len(data):
            continue
        pcrds.append({
            'offset': off,
            'idx_count': idx_count,
            'vtx_count': vtx_count,
            'idx_off': idx_off,
            'vtx_off': vtx_off,
        })
    return pcrds


def assign_pcrds_to_zones(data, zones, pcrds):
    zone_pcrds = {z['name']: [] for z in zones}
    zone_pcrds['default'] = []

    for pcrd in pcrds:
        vtx_count = pcrd['vtx_count']
        vtx_off = pcrd['vtx_off']
        if vtx_count == 0:
            continue

        cx, cy, cz = 0.0, 0.0, 0.0
        for j in range(vtx_count):
            x, y, z = struct.unpack_from('<3f', data, vtx_off + j * 24)
            cx += x
            cy += y
            cz += z
        cx /= vtx_count
        cy /= vtx_count
        cz /= vtx_count

        best = None
        best_dist = float('inf')
        for z in zones:
            zx = (z['bmin'][0] + z['bmax'][0]) / 2
            zy = (z['bmin'][1] + z['bmax'][1]) / 2
            zz = (z['bmin'][2] + z['bmax'][2]) / 2
            d = (cx - zx) ** 2 + (cy - zy) ** 2 + (cz - zz) ** 2
            if d < best_dist:
                best_dist = d
                best = z['name']
            if (z['bmin'][0] - 5 <= cx <= z['bmax'][0] + 5 and
                z['bmin'][1] - 5 <= cy <= z['bmax'][1] + 5 and
                z['bmin'][2] - 5 <= cz <= z['bmax'][2] + 5):
                best = z['name']
                break

        if best:
            zone_pcrds[best].append(pcrd)
        else:
            zone_pcrds['default'].append(pcrd)

    return zone_pcrds


def strip_to_triangles(indices):
    tris = []
    for i in range(2, len(indices)):
        a, b, c = indices[i - 2], indices[i - 1], indices[i]
        if a == b or b == c or a == c:
            continue
        if (i - 2) % 2 == 0:
            tris.append((a, b, c))
        else:
            tris.append((a, c, b))
    return tris


def write_zone_obj(data, zone_name, pcrds, out_path):
    lines = ['# Zone: %s\n' % zone_name]
    v_offset = 0
    face_count = 0

    for pcrd in pcrds:
        idx_count = pcrd['idx_count']
        vtx_count = pcrd['vtx_count']
        vtx_off = pcrd['vtx_off']
        idx_off = pcrd['idx_off']

        for j in range(vtx_count):
            x, y, z = struct.unpack_from('<3f', data, vtx_off + j * 24)
            lines.append('v %.6f %.6f %.6f' % (x, y, z))

        indices = []
        for j in range(idx_count):
            idx = struct.unpack_from('<H', data, idx_off + j * 2)[0]
            indices.append(idx)

        for a, b, c in strip_to_triangles(indices):
            lines.append('f %d %d %d' % (v_offset + a + 1, v_offset + b + 1, v_offset + c + 1))
            face_count += 1

        v_offset += vtx_count

    with open(out_path, 'w') as f:
        f.write('\n'.join(lines))

    return v_offset, face_count


def main():
    if len(sys.argv) < 2:
        print('Usage: python pcw_mesh.py <file.pcw> [zone_name ...]')
        print('If no zone names given, extracts all zones.')
        sys.exit(1)

    pcw_path = sys.argv[1]
    filter_zones = sys.argv[2:] if len(sys.argv) > 2 else None

    data = open(pcw_path, 'rb').read()
    base_name = os.path.splitext(os.path.basename(pcw_path))[0]

    zones = read_zones(data)
    pcrds = read_pcrds(data)
    zone_pcrds = assign_pcrds_to_zones(data, zones, pcrds)

    for z in zones:
        name = z['name']
        if filter_zones and name not in filter_zones:
            continue
        pcrd_list = zone_pcrds[name]
        if not pcrd_list:
            print('%s: no meshes' % name)
            continue
        out_path = '%s_%s.obj' % (base_name, name)
        verts, faces = write_zone_obj(data, name, pcrd_list, out_path)
        print('%s: %d verts, %d faces -> %s' % (name, verts, faces, out_path))


if __name__ == '__main__':
    main()
