"""Readers used by the interactive Eragon resource viewer."""
from dataclasses import dataclass, field
import math
import re
import struct

import numpy as np


@dataclass
class Resource:
    name: str
    kind: str
    offset: int
    size: int
    data: bytes = field(repr=False)
    children: list = field(default_factory=list)


@dataclass
class Mesh:
    name: str
    positions: np.ndarray
    normals: np.ndarray
    uv: np.ndarray
    triangles: np.ndarray
    joints: np.ndarray | None = None
    weights: np.ndarray | None = None
    visible: bool = True


@dataclass
class Model:
    name: str
    meshes: list
    texture: object = None
    frames: list = field(default_factory=list)
    bones: list = field(default_factory=list)
    clips: list = field(default_factory=list)
    secondary_texture: object = None
    secondary_from: int = 3


def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def wad_resources(data):
    if data[:8] != b"wad\x00pc\x00\x00":
        raise ValueError("Это не WAD-архив Eragon")
    count = _u32(data, 0x1C)
    resources = []
    seen = set()
    for i in range(count):
        directory, ident = struct.unpack_from("<II", data, 0x28 + i * 8)
        _flags, size, offset, _pad = struct.unpack_from("<IIII", data, directory)
        if offset in seen or not size or offset + size > len(data):
            continue
        seen.add(offset)
        magic = data[offset:offset + 4]
        kind = {
            b"NM40": "model", b"aniz": "animation_bank", b"PCIM": "texture",
            b"adat": "script", b"brxb": "cinematic", b"BSH\x00": "manifest",
            b"NAVM": "navmesh", b"OBSS": "obstacle", b"SCT\x00": "script",
            b"play": "playlist", b"DBDB": "data", b"TBLB": "table",
        }.get(magic, "binary")
        resources.append(Resource(f"{ident:04d} {magic.decode('ascii', 'replace')}",
                                  kind, offset, size, data[offset:offset + size]))
    resources.sort(key=lambda r: r.offset)
    for resource in resources:
        if resource.kind == "animation_bank":
            resource.children = animation_clips(resource.data)
    return resources


def animation_clips(data):
    clips = []
    for match in re.finditer(b"anim", data):
        offset = match.start()
        if offset + 0x70 > len(data):
            continue
        version, size = struct.unpack_from("<I7xI", data, offset + 4)
        if version != 8 or not 0xB0 <= size <= len(data) - offset:
            continue
        name = data[offset + 0x6C:offset + 0x9C].split(b"\0")[0].decode("ascii", "replace")
        if not name:
            continue
        duration = _u32(data, offset + 8)
        tracks = _u32(data, offset + 0x2C)
        clips.append(Resource(name, "animation_clip", offset, size,
                              data[offset:offset + size]))
        clips[-1].duration = duration / 1000.0
        clips[-1].tracks = tracks
    return clips


def pcw_resources(data):
    if data[:4] != b"PCWB":
        raise ValueError("Это не PCW-файл Eragon")
    textures = []
    for match in re.finditer(b"PCIM", data):
        offset = match.start()
        if offset + 20 > len(data):
            continue
        version, _inline, size, dds_offset = struct.unpack_from("<IIII", data, offset + 4)
        if version == 1 and 128 <= size <= len(data) - dds_offset and data[dds_offset:dds_offset + 4] == b"DDS ":
            textures.append(Resource(f"PCIM {offset:08X}", "texture", offset, size,
                                     data[dds_offset:dds_offset + size]))
    model = Resource("Мир PCW", "model", 0, len(data), data)
    return [model, *textures]


def dds_image(data):
    from PIL import Image
    if data[:4] == b"PCIM":
        version, inline, size, dds_offset = struct.unpack_from("<IIII", data, 4)
        start = 193 if data[193:197] == b"DDS " else dds_offset
        if version != 1 or data[start:start + 4] != b"DDS ":
            raise ValueError("В PCIM не найден DDS")
        data = data[start:start + size]
    if data[:4] != b"DDS " or len(data) < 128:
        raise ValueError("Неверный DDS")
    height, width = struct.unpack_from("<II", data, 12)
    fourcc = data[84:88]
    if width <= 0 or height <= 0 or width > 16384 or height > 16384:
        raise ValueError("Некорректный размер DDS")
    if fourcc == b"\0\0\0\0":
        pixels = np.frombuffer(data, dtype=np.uint8, count=width * height * 4,
                               offset=128).reshape(height, width, 4).copy()
        return Image.fromarray(pixels[:, :, [2, 1, 0, 3]], "RGBA")
    if fourcc not in (b"DXT1", b"DXT3", b"DXT5"):
        raise ValueError(f"DDS {fourcc!r} пока не поддерживается")
    block_size = 8 if fourcc == b"DXT1" else 16
    rows, columns = (height + 3) // 4, (width + 3) // 4
    output = np.zeros((rows * 4, columns * 4, 4), dtype=np.uint8)
    for row in range(rows):
        for column in range(columns):
            start = 128 + (row * columns + column) * block_size
            block = data[start:start + block_size]
            if len(block) != block_size:
                continue
            alpha = np.full((4, 4), 255, dtype=np.uint8)
            color_block = block
            if fourcc != b"DXT1":
                alpha = _decode_dxt_alpha(block[:8], fourcc == b"DXT5")
                color_block = block[8:]
            colors = _decode_dxt_color(color_block, fourcc == b"DXT1")
            output[row * 4:row * 4 + 4, column * 4:column * 4 + 4, :3] = colors
            output[row * 4:row * 4 + 4, column * 4:column * 4 + 4, 3] = alpha
    return Image.fromarray(output[:height, :width], "RGBA")


def _decode_dxt_color(block, dxt1):
    c0, c1, bits = struct.unpack_from("<HHI", block)
    palette = np.empty((4, 3), dtype=np.uint8)
    for i, value in enumerate((c0, c1)):
        palette[i] = ((value >> 11) * 255 // 31,
                      ((value >> 5) & 63) * 255 // 63,
                      (value & 31) * 255 // 31)
    if not dxt1 or c0 > c1:
        palette[2] = (2 * palette[0].astype(int) + palette[1]) // 3
        palette[3] = (palette[0].astype(int) + 2 * palette[1]) // 3
    else:
        palette[2] = (palette[0].astype(int) + palette[1]) // 2
        palette[3] = 0
    indices = (bits >> (2 * np.arange(16, dtype=np.uint32))) & 3
    return palette[indices].reshape(4, 4, 3)


def _decode_dxt_alpha(block, interpolated):
    if not interpolated:
        values = np.frombuffer(block, dtype=np.uint8)
        bits = int.from_bytes(block, "little")
        return (((bits >> (3 * np.arange(16, dtype=np.uint64))) & 15) * 17).astype(np.uint8).reshape(4, 4)
    a0, a1 = block[0], block[1]
    palette = np.empty(8, dtype=np.uint8)
    palette[:2] = a0, a1
    if a0 > a1:
        for i in range(1, 7):
            palette[i + 1] = ((7 - i) * a0 + i * a1) // 7
    else:
        for i in range(1, 5):
            palette[i + 1] = ((5 - i) * a0 + i * a1) // 5
        palette[6:] = 0, 255
    bits = int.from_bytes(block[2:], "little")
    indices = (bits >> (3 * np.arange(16, dtype=np.uint64))) & 7
    return palette[indices].reshape(4, 4)


def _triangles(indices):
    result = []
    for i in range(2, len(indices)):
        a, b, c = int(indices[i - 2]), int(indices[i - 1]), int(indices[i])
        if a == b or b == c or a == c:
            continue
        result.append((a, b, c) if i % 2 == 0 else (a, c, b))
    return np.asarray(result, dtype=np.int32).reshape(-1, 3)


def _pcrd_blocks(data, base, skinned):
    blocks = []
    for match in re.finditer(b"PCRD", data):
        offset = match.start()
        if offset + 28 > len(data) or _u32(data, offset + 4) != 2:
            continue
        stride, index_count, vertex_count, index_offset, vertex_offset = struct.unpack_from("<5I", data, offset + 8)
        if stride not in ((52, 12) if skinned else (24,)):
            continue
        if not 0 < vertex_count < 200000 or not 0 < index_count < 1000000:
            continue
        if index_offset + index_count * 2 > len(data) or vertex_offset + vertex_count * stride > len(data):
            continue
        indices = np.frombuffer(data, dtype="<u2", count=index_count, offset=index_offset)
        if skinned:
            if any(_u32(data, offset + field) != 0 for field in range(28, 48, 4)):
                continue
            if np.any(indices >= vertex_count):
                continue
        triangles = indices.astype(np.int32).reshape(-1, 3) if skinned else _triangles(indices)
        blocks.append((offset, stride, vertex_count, vertex_offset, triangles))
    return blocks


def pcw_model(data):
    meshes = []
    for number, (_offset, stride, count, vertex_offset, triangles) in enumerate(_pcrd_blocks(data, 0, False)):
        vertices = np.frombuffer(data, dtype=np.uint8, count=count * stride,
                                 offset=vertex_offset).reshape(count, stride)
        positions = vertices[:, :12].copy().view("<f4")
        uv = vertices[:, 16:24].copy().view("<f4")
        if not np.isfinite(positions).all() or np.max(np.abs(positions)) > 1e7:
            continue
        meshes.append(Mesh(f"PCRD {number}", positions, _normals(positions, triangles), uv, triangles))
    return Model("Мир PCW", meshes)


def nm40_model(data, texture=None, skeleton=None):
    name = skeleton[0] if skeleton else "Персонаж NM40"
    blocks = _pcrd_blocks(data, 0, True)
    meshes, frames = [], []
    for number, (offset, stride, count, vertex_offset, triangles) in enumerate(blocks):
        vertices = np.frombuffer(data, dtype=np.uint8, count=count * stride,
                                 offset=vertex_offset).reshape(count, stride)
        positions = vertices[:, :12].copy().view("<f4")
        if stride == 52:
            normals = vertices[:, 12:24].copy().view("<f4")
            uv = vertices[:, 24:32].copy().view("<f4")
            joints = vertices[:, 32:36].copy()
            weights = vertices[:, 36:52].copy().view("<f4")
            meshes.append(Mesh(f"Часть {len(meshes)}", positions, normals, uv,
                               triangles, joints, weights))
        elif meshes:
            frames.append(positions)
    bones = parse_hierarchy(skeleton[1]) if skeleton else []
    clips = animation_clips(skeleton[1]) if skeleton else []
    _select_detailed_lods(meshes)
    return Model(name, meshes, texture, frames, bones, clips)


def _select_detailed_lods(meshes):
    bounds = [(mesh.positions.min(axis=0), mesh.positions.max(axis=0)) for mesh in meshes]
    for i, first in enumerate(meshes):
        for j in range(i + 1, len(meshes)):
            second = meshes[j]
            a0, a1 = bounds[i]
            b0, b1 = bounds[j]
            a_size, b_size = a1 - a0, b1 - b0
            extent = np.maximum(a_size, b_size)
            similar = np.all(np.abs((a1 + a0) / 2 - (b1 + b0) / 2) <= extent * 0.12)
            similar &= np.all(np.minimum(a_size, b_size) >= extent * 0.55)
            if similar:
                if len(first.positions) >= len(second.positions):
                    second.visible = False
                else:
                    first.visible = False


def parse_hierarchy(aniz):
    hier_offset = _u32(aniz, 0x0C)
    if hier_offset + 28 > len(aniz) or aniz[hier_offset:hier_offset + 4] != b"hier":
        return []
    count, bind_offset, parent_offset = struct.unpack_from("<I4xII", aniz, hier_offset + 8)
    if count > 512 or hier_offset + bind_offset + count * 192 > len(aniz):
        return []
    parents = aniz[hier_offset + parent_offset:hier_offset + parent_offset + count]
    bones = []
    for index in range(count):
        values = struct.unpack_from("<16f", aniz, hier_offset + bind_offset + index * 192)
        matrix = np.asarray(values, dtype=np.float64).reshape(4, 4)
        bones.append({"parent": parents[index] - 1, "matrix": matrix})
    return bones


def skeleton_segments(bones):
    world = []
    for bone in bones:
        world.append(bone["matrix"][3, :3])
    return [(world[i], world[bone["parent"]]) for i, bone in enumerate(bones)
            if 0 <= bone["parent"] < len(world)]


def _normals(positions, triangles):
    normals = np.zeros_like(positions, dtype=np.float64)
    if len(triangles):
        a, b, c = (positions[triangles[:, i]] for i in range(3))
        cross = np.cross(b - a, c - a)
        for i in range(3):
            np.add.at(normals, triangles[:, i], cross)
    lengths = np.linalg.norm(normals, axis=1)
    normals[lengths > 1e-12] /= lengths[lengths > 1e-12, None]
    normals[lengths <= 1e-12] = (0, 0, 1)
    return normals.astype(np.float32)


def bind_nm40_resources(resources):
    result = []
    for index, resource in enumerate(resources):
        if resource.kind != "model" or not resource.data.startswith(b"NM40"):
            continue
        texture = None
        secondary_texture = None
        skeleton = None
        for other in resources[index + 1:]:
            if other.kind == "model":
                break
            if other.kind == "animation_bank" and skeleton is None:
                skeleton = (resource.name, other.data)
                resource.children = list(other.children)
                other.children = []
            if other.kind == "texture":
                try:
                    if texture is None:
                        texture = dds_image(other.data)
                    elif secondary_texture is None:
                        secondary_texture = dds_image(other.data)
                except Exception:
                    pass
        model = nm40_model(resource.data, texture, skeleton)
        model.secondary_texture = secondary_texture
        result.append((resource, model))
    return result
