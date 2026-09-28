#!/usr/bin/env python3
"""Convert Eragon world geometry (.pcw) to Collada .dae or glTF 2.0.

Reads zone PCRD triangle meshes (POSITION / NORMAL / TEXCOORD_0 / COLOR_0),
groups them by zone, and writes the embedded BGRA8888 DDS textures beside the
scene file as raw .dds. The mesh<->texture binding is not stored explicitly in
the .pcw, so materials come from an editable JSON config (--materials), or
--guess-materials (textures by file order), or default gray.

Meshes with identical geometry are deduplicated into "models"; the config
assigns a texture per model, which applies to all its instances.

Unity 2017 imports .dae natively (glTF does not). The game data is Z-up; the
scene is rotated -90 deg around X so it lands Y-up in Unity.

Usage:
  python converter.py BrCamp.pcw [--outdir out] [--format dae|gltf]
  python converter.py BrCamp.pcw --write-material-map     # skeleton + csv
  python converter.py BrCamp.pcw --materials materials.BrCamp.json
"""
import argparse
import csv
import hashlib
import json
import os
import re
import struct
import sys

TEXDIR = "textures"


# ---------------------------------------------------------------- pcw reading

def read_zones(data):
    zone_dir_off = struct.unpack_from("<I", data, 0x60)[0]
    offsets = []
    for i in range(40):
        v = struct.unpack_from("<I", data, zone_dir_off + i * 4)[0]
        if v == 0:
            break
        if not (24 <= v < len(data) and v + 0xD0 <= len(data)):
            break  # adjacent data after the last real zone ("Default")
        name = data[v:v + 16].split(b"\x00")[0]
        if not (name and all(31 < c < 127 for c in name)):
            break
        offsets.append(v)
    zones = []
    for zoff in offsets:
        name = data[zoff:zoff + 16].split(b"\x00")[0].decode("ascii", "replace")
        bmin = struct.unpack_from("<3f", data, zoff + 16)
        bmax = struct.unpack_from("<3f", data, zoff + 32)
        zones.append({"name": name, "bmin": bmin, "bmax": bmax, "offset": zoff})
    return zones


def read_pcrds(data):
    pcrds = []
    for m in re.finditer(b"PCRD", data):
        off = m.start()
        if data[off + 4:off + 8] != b"\x02\x00\x00\x00":
            continue
        idx_count = struct.unpack_from("<I", data, off + 0x0C)[0]
        vtx_count = struct.unpack_from("<I", data, off + 0x10)[0]
        idx_off = struct.unpack_from("<I", data, off + 0x14)[0]
        vtx_off = struct.unpack_from("<I", data, off + 0x18)[0]
        if idx_count > 100000 or vtx_count > 100000:
            continue
        if vtx_off + vtx_count * 24 > len(data) or idx_off + idx_count * 2 > len(data):
            continue
        pcrds.append({
            "offset": off, "idx_count": idx_count, "vtx_count": vtx_count,
            "idx_off": idx_off, "vtx_off": vtx_off,
        })
    return pcrds


def assign_pcrds_to_zones(data, zones, pcrds):
    result = {z["name"]: [] for z in zones}
    result["default"] = []
    for pcrd in pcrds:
        n = pcrd["vtx_count"]
        vx = pcrd["vtx_off"]
        if n == 0:
            continue
        cx = cy = cz = 0.0
        for j in range(n):
            x, y, z = struct.unpack_from("<3f", data, vx + j * 24)
            cx += x; cy += y; cz += z
        cx /= n; cy /= n; cz /= n
        best, bd = None, float("inf")
        for z in zones:
            zx = (z["bmin"][0] + z["bmax"][0]) / 2
            zy = (z["bmin"][1] + z["bmax"][1]) / 2
            zz = (z["bmin"][2] + z["bmax"][2]) / 2
            d = (cx - zx) ** 2 + (cy - zy) ** 2 + (cz - zz) ** 2
            if d < bd:
                bd = d
                best = z["name"]
            if (z["bmin"][0] - 5 <= cx <= z["bmax"][0] + 5 and
                z["bmin"][1] - 5 <= cy <= z["bmax"][1] + 5 and
                z["bmin"][2] - 5 <= cz <= z["bmax"][2] + 5):
                best = z["name"]
                break
        result[best if best else "default"].append(pcrd)
    return result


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


def is_finite(vals):
    for v in vals:
        if v != v or abs(v) > 1.0e7:
            return False
    return True


def vertex_normals(tris, pos):
    norm = [[0.0, 0.0, 0.0] for _ in pos]
    for a, b, c in tris:
        p0, p1, p2 = pos[a], pos[b], pos[c]
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        for idx in (a, b, c):
            norm[idx][0] += nx; norm[idx][1] += ny; norm[idx][2] += nz
    out = []
    for x, y, z in norm:
        l = (x * x + y * y + z * z) ** 0.5
        if l > 0:
            out.append((x / l, y / l, z / l))
        else:
            out.append((0.0, 0.0, 1.0))
    return out


# --------------------------------------------------------------- textures

def extract_textures(data, outdir):
    tex_dir = os.path.join(outdir, TEXDIR)
    os.makedirs(tex_dir, exist_ok=True)
    dds_info = []
    for m in re.finditer(b"PCIM", data):
        p = m.start()
        ver, _, dds_bytes, dds_off = struct.unpack_from("<IIII", data, p + 4)
        if dds_off and dds_off + 4 <= len(data) and data[dds_off:dds_off + 4] == b"DDS ":
            dds_info.append({"desc_off": p, "dds_off": dds_off, "size": dds_bytes})
    dds_info.sort(key=lambda t: t["dds_off"])
    images = []
    for i, info in enumerate(dds_info):
        if data[info["dds_off"]:info["dds_off"] + 4] != b"DDS ":
            continue
        fname = "%s_tex%02d.dds" % (TEXDIR, i)
        dds = data[info["dds_off"]:info["dds_off"] + info["size"]]
        with open(os.path.join(outdir, fname), "wb") as f:
            f.write(dds)
        w = struct.unpack_from("<I", dds, 16)[0]
        h = struct.unpack_from("<I", dds, 12)[0]
        images.append({"uri": fname, "name": fname, "w": w, "h": h})
    return images


def _atlas_idx(images):
    """Largest texture (w*h) is the world's ground atlas candidate."""
    return max(range(len(images)), key=lambda i: images[i]["w"] * images[i]["h"])


# ---------------------------------------------------------------- build scene

def build_scene(data):
    zones = read_zones(data)
    pcrds = read_pcrds(data)
    zone_pcrds = assign_pcrds_to_zones(data, zones, pcrds)

    meshes = []
    groups = []
    skipped = 0
    total_faces = 0

    for z in zones:
        pcrd_list = zone_pcrds.get(z["name"], [])
        if not pcrd_list:
            continue
        child_ids = []
        for pcrd in pcrd_list:
            n = pcrd["vtx_count"]
            vx, ix = pcrd["vtx_off"], pcrd["idx_off"]
            pos = [struct.unpack_from("<3f", data, vx + j * 24) for j in range(n)]
            packed = [struct.unpack_from("<I", data, vx + j * 24 + 12)[0] for j in range(n)]
            uv = [struct.unpack_from("<2f", data, vx + j * 24 + 16) for j in range(n)]
            if not is_finite([c for p in pos for c in p]) or \
               not is_finite([c for p in uv for c in p]):
                skipped += 1
                continue
            raw_idx = [struct.unpack_from("<H", data, ix + j * 2)[0] for j in range(pcrd["idx_count"])]
            tris = strip_to_triangles(raw_idx)
            idx = [v for tri in tris for v in tri]
            total_faces += len(tris)
            norm = vertex_normals(tris, pos)
            color = [((c >> 16) & 255, (c >> 8) & 255, c & 255, 255) for c in packed]
            mesh_id = len(meshes)
            meshes.append({
                "name": "%s_pcrd@%08x" % (z["name"], pcrd["offset"]),
                "zone": z["name"],
                "pos": pos, "norm": norm, "uv": uv, "color": color,
                "indices": idx, "material": -1,
            })
            child_ids.append(mesh_id)
        if child_ids:
            groups.append({"name": z["name"], "children": child_ids})
    return {"name": "world", "groups": groups, "meshes": meshes,
            "skipped": skipped, "total_faces": total_faces}


# ---------------------------------------------------------------- materials

def assign_model_ids(scene):
    """Group meshes with identical geometry into a 'model' (material unit)."""
    hashes = {}
    models = []
    for i, m in enumerate(scene["meshes"]):
        h = hashlib.sha1()
        h.update(struct.pack("<%df" % (len(m["pos"]) * 3),
                             *[c for p in m["pos"] for c in p]))
        h.update(struct.pack("<%df" % (len(m["uv"]) * 2),
                             *[c for p in m["uv"] for c in p]))
        h.update(b"".join(struct.pack("<4B", *c) for c in m["color"]))
        key = h.hexdigest()
        if key not in hashes:
            hashes[key] = len(models)
            models.append({
                "id": len(models), "name": m["name"], "zone": m["zone"],
                "count": 0, "mesh_ids": [], "texture": None,
            })
        models[hashes[key]]["count"] += 1
        models[hashes[key]]["mesh_ids"].append(i)
        m["model"] = hashes[key]
    scene["models"] = models


def _tex_to_idx(t, images):
    if t is None:
        return None
    if isinstance(t, str):
        tlow = t.lower()
        for i, im in enumerate(images):
            if tlow in im["uri"].lower() or tlow in im["name"].lower():
                return i
        raise ValueError("unknown texture in config: %r" % t)
    return int(t)


def resolve_materials(scene, images, cfg, guess=False, auto=False):
    """mesh['material'] = texture index, or len(images) for default gray."""
    n = len(images)
    if n == 0:
        for m in scene["meshes"]:
            m["material"] = 0
        return
    dflt = cfg.get("default_texture") if cfg else None
    model_cfg = (cfg or {}).get("models", {})
    atlas = _atlas_idx(images)
    tex_seen = set()
    for m in scene["meshes"]:
        t = None
        mc = model_cfg.get("model%04d" % m["model"])
        if isinstance(mc, dict) and "texture" in mc:
            t = mc["texture"]
        if t is None:
            t = dflt
        if t is None and auto:
            if len(m["pos"]) < 20:  # tiny meshes are props; leave gray for manual
                t = None
            else:
                t = atlas  # big chunks: world ground atlas (largest texture)
        if t is None and guess:
            t = m["model"] % n
        if t is None:
            m["material"] = n
        else:
            m["material"] = _tex_to_idx(t, images)
            if not (0 <= m["material"] < n):
                m["material"] = n
            tex_seen.add(m["material"])
    return tex_seen


def write_material_map(scene, images, outdir, base, auto=True):
    n = len(images)
    dflt = n if n else 0
    atlas = _atlas_idx(images) if n else 0
    model_list = sorted(scene["models"], key=lambda mo: mo["id"])
    models = {}
    for mo in model_list:
        meshes = [scene["meshes"][i]["name"] for i in mo["mesh_ids"]]
        # baseline: big chunk -> world ground atlas; tiny prop -> gray (None)
        tiny = len(scene["meshes"][mo["mesh_ids"][0]]["pos"]) < 20
        models["model%04d" % mo["id"]] = {
            "texture": None if (auto and tiny) else (atlas if auto else dflt),
            "name": mo["name"],
            "zone": mo["zone"],
            "count": mo["count"],
            "meshes": meshes,
        }
    doc = {
        "//": "Assign 'texture' per model (int texture index, or filename substring)",
        "default_texture": dflt,
        "textures": [{"index": i, "file": im["uri"],
                      "size": "?"} for i, im in enumerate(images)],
        "models": models,
    }
    cfg_path = os.path.join(outdir, "materials.%s.json" % base)
    json.dump(doc, open(cfg_path, "w", encoding="utf8"), indent=1)
    # csv report
    csv_path = os.path.join(outdir, "material_report.%s.csv" % base)
    with open(csv_path, "w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(["mesh_id", "model", "zone", "name", "vertices", "faces",
                    "u_span", "v_span"])
        for i, m in enumerate(scene["meshes"]):
            us = [p[0] for p in m["uv"]]
            vs = [p[1] for p in m["uv"]]
            w.writerow([i, "model%04d" % m["model"], m["zone"], m["name"],
                        len(m["pos"]), len(m["indices"]) // 3,
                        "%.1f" % (max(us) - min(us)),
                        "%.1f" % (max(vs) - min(vs))])
    return cfg_path, csv_path


# ---------------------------------------------------------------- glTF writer

def write_gltf(scene, images, outdir, base):
    gltf = {
        "asset": {"version": "2.0", "generator": "eragon converter"},
        "scene": 0, "scenes": [{"nodes": [0], "name": base}],
        "nodes": [], "meshes": [], "materials": [],
        "bufferViews": [], "accessors": [], "samplers": [],
        "textures": [], "images": [], "buffers": [],
    }
    gltf["nodes"].append({"name": base + "_root",
                          "rotation": [-0.7071067811865476, 0, 0, 0.7071067811865476],
                          "children": []})
    gltf["samplers"].append({})
    for im in images:
        img_i = len(gltf["images"])
        gltf["images"].append({"uri": im["uri"]})
        tex_i = len(gltf["textures"])
        gltf["textures"].append({"sampler": 0, "source": img_i})
        gltf["materials"].append({"pbrMetallicRoughness": {
            "baseColorTexture": {"index": tex_i},
            "metallicFactor": 0.0, "roughnessFactor": 1.0,
        }, "name": im["name"]})
    gltf["materials"].append({"pbrMetallicRoughness": {
        "baseColorFactor": [0.75, 0.75, 0.75, 1.0],
        "metallicFactor": 0.0, "roughnessFactor": 1.0,
    }, "name": "default_gray"})

    bin_data = bytearray()

    def view(buf):
        gltf["bufferViews"].append({
            "buffer": 0, "byteOffset": len(bin_data), "byteLength": len(buf),
        })
        bin_data.extend(buf)
        return len(gltf["bufferViews"]) - 1

    def accessor(vid, count, comp, ctype, minmax=None, normalized=None):
        a = {"bufferView": vid, "byteOffset": 0, "componentType": comp,
             "count": count, "type": ctype}
        if minmax is not None:
            a["min"], a["max"] = minmax
        if normalized:
            a["normalized"] = True
        gltf["accessors"].append(a)
        return len(gltf["accessors"]) - 1

    for z in scene["groups"]:
        node_ids = []
        for mid in z["children"]:
            m = scene["meshes"][mid]
            n = len(m["pos"])
            mn = [min(p[k] for p in m["pos"]) for k in range(3)]
            mx = [max(p[k] for p in m["pos"]) for k in range(3)]
            idx_max = max(m["indices"]) if m["indices"] else 0
            comp = 5123 if idx_max < 65536 else 5125
            idx_bytes = (struct.pack("<%dI" % len(m["indices"]), *m["indices"])
                         if comp == 5125 else
                         struct.pack("<%dH" % len(m["indices"]), *m["indices"]))
            a_pos = accessor(view(struct.pack("<%df" % (n * 3),
                             *[c for p in m["pos"] for c in p])), n, 5126, "VEC3",
                             ([round(v, 4) for v in mn], [round(v, 4) for v in mx]))
            a_norm = accessor(view(struct.pack("<%df" % (n * 3),
                              *[c for p in m["norm"] for c in p])), n, 5126, "VEC3")
            a_uv = accessor(view(struct.pack("<%df" % (n * 2),
                            *[c for p in m["uv"] for c in p])), n, 5126, "VEC2")
            a_col = accessor(view(b"".join(struct.pack("<4B", *c) for c in m["color"])),
                             n, 5121, "VEC4", normalized=True)
            a_idx = accessor(view(idx_bytes), len(m["indices"]), comp, "SCALAR")
            prim = {"attributes": {"POSITION": a_pos, "NORMAL": a_norm,
                                   "TEXCOORD_0": a_uv, "COLOR_0": a_col},
                    "indices": a_idx, "mode": 4, "material": m["material"]}
            mesh_id = len(gltf["meshes"])
            gltf["meshes"].append({"primitives": [prim], "name": m["name"]})
            node_id = len(gltf["nodes"])
            gltf["nodes"].append({"mesh": mesh_id, "name": m["name"]})
            node_ids.append(node_id)
        if node_ids:
            group = len(gltf["nodes"])
            gltf["nodes"].append({"children": node_ids, "name": z["name"]})
            gltf["nodes"][0]["children"].append(group)

    gltf["buffers"].append({"uri": base + ".bin", "byteLength": len(bin_data)})
    with open(os.path.join(outdir, base + ".bin"), "wb") as f:
        f.write(bin_data)
    with open(os.path.join(outdir, base + ".gltf"), "w", encoding="utf8") as f:
        json.dump(gltf, f)
    return base + ".gltf"


# ---------------------------------------------------------------- Collada writer

def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _f(v):
    return "%.6f" % v


def _fa(vals):
    return " ".join(_f(v) for v in vals)


def _ia(vals):
    return " ".join(str(v) for v in vals)


def write_dae(scene, images, outdir, base):
    mats = [{"uri": im["uri"], "name": im["name"]} for im in images]
    mats.append({"uri": None, "name": "default_gray"})
    L = []
    append = L.append
    append('<?xml version="1.0" encoding="utf-8"?>')
    append('<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">')
    append('  <asset><contributor><author>eragon converter</author></contributor>')
    append('    <created>2026-09-08T00:00:00</created><modified>2026-09-08T00:00:00</modified>')
    append('    <unit name="meter" meter="1"/><up_axis>Y_UP</up_axis></asset>')

    if images:
        append('  <library_images>')
        for i, im in enumerate(images):
            append('    <image id="img%d" name="%s"><init_from>%s</init_from></image>'
                   % (i, _esc(im["name"]), _esc(im["uri"])))
        append('  </library_images>')

    append('  <library_effects>')
    for i, mt in enumerate(mats):
        append('    <effect id="fx%d" name="%s"><profile_COMMON>' % (i, _esc(mt["name"])))
        if mt.get("uri"):
            append('      <newparam sid="sf%d"><surface type="2D"><init_from>img%d</init_from></surface></newparam>' % (i, i))
            append('      <newparam sid="sp%d"><sampler2D><source>sf%d</source></sampler2D></newparam>' % (i, i))
            append('      <technique sid="common"><phong><diffuse><texture texture="sp%d" texcoord="UVMap0"/></diffuse>'
                   '<specular><color>0 0 0 1</color></specular><shininess><float>10</float></shininess></phong></technique>' % i)
        else:
            append('      <technique sid="common"><phong><diffuse><color>0.75 0.75 0.75 1</color></diffuse>'
                   '<specular><color>0 0 0 1</color></specular><shininess><float>10</float></shininess></phong></technique>')
        append('    </profile_COMMON></effect>')
    append('  </library_effects>')

    append('  <library_materials>')
    for i, mt in enumerate(mats):
        append('    <material id="mat%d" name="%s"><instance_effect url="#fx%d"/></material>'
               % (i, _esc(mt["name"]), i))
    append('  </library_materials>')

    append('  <library_geometries>')
    for i, m in enumerate(scene["meshes"]):
        gid = "geo%d" % i
        append('    <geometry id="%s" name="%s"><mesh>' % (gid, _esc(m["name"])))
        n = len(m["pos"])
        append('      <source id="%s-pos"><float_array id="%s-pos-arr" count="%d">%s</float_array>'
               % (gid, gid, n * 3, _fa([c for p in m["pos"] for c in p])))
        append('        <technique_common><accessor source="#%s-pos-arr" count="%d" stride="3">'
               '<param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/>'
               '</accessor></technique_common></source>' % (gid, n))
        append('      <source id="%s-norm"><float_array id="%s-norm-arr" count="%d">%s</float_array>'
               % (gid, gid, n * 3, _fa([c for p in m["norm"] for c in p])))
        append('        <technique_common><accessor source="#%s-norm-arr" count="%d" stride="3">'
               '<param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/>'
               '</accessor></technique_common></source>' % (gid, n))
        append('      <source id="%s-uv"><float_array id="%s-uv-arr" count="%d">%s</float_array>'
               % (gid, gid, n * 2, _fa([c for p in m["uv"] for c in p])))
        append('        <technique_common><accessor source="#%s-uv-arr" count="%d" stride="2">'
               '<param name="S" type="float"/><param name="T" type="float"/></accessor></technique_common></source>'
               % (gid, n))
        append('      <source id="%s-col"><float_array id="%s-col-arr" count="%d">%s</float_array>'
               % (gid, gid, n * 4, _fa([c / 255.0 for p in m["color"] for c in p])))
        append('        <technique_common><accessor source="#%s-col-arr" count="%d" stride="4">'
               '<param name="R" type="float"/><param name="G" type="float"/><param name="B" type="float"/>'
               '<param name="A" type="float"/></accessor></technique_common></source>' % (gid, n))
        append('      <vertices id="%s-vtx"><input semantic="POSITION" source="#%s-pos"/></vertices>' % (gid, gid))
        tcount = len(m["indices"]) // 3
        append('      <triangles material="mat%d" count="%d">' % (m["material"], tcount))
        append('        <input semantic="VERTEX" source="#%s-vtx" offset="0"/>' % gid)
        append('        <input semantic="NORMAL" source="#%s-norm" offset="1"/>' % gid)
        append('        <input semantic="TEXCOORD" source="#%s-uv" offset="2" set="0"/>' % gid)
        append('        <input semantic="COLOR" source="#%s-col" offset="3"/>' % gid)
        pvalues = []
        for k in range(0, len(m["indices"]), 3):
            for vi in m["indices"][k:k + 3]:
                pvalues.extend((str(vi),) * 4)
        append('        <p>%s</p></triangles>' % " ".join(pvalues))
        append('    </mesh></geometry>')
    append('  </library_geometries>')

    append('  <library_visual_scenes>')
    append('    <visual_scene id="Scene" name="%s">' % _esc(base))
    append('      <node id="root" name="root">')
    append('        <rotate sid="axisZtoY">1 0 0 -90</rotate>')
    for z in scene["groups"]:
        append('        <node id="%s" name="%s">' % (_esc(z["name"]), _esc(z["name"])))
        for mid in z["children"]:
            m = scene["meshes"][mid]
            nodeid = _esc("n%d" % mid)
            append('          <node id="%s" name="%s">' % (nodeid, _esc(m["name"])))
            append('            <matrix sid="transform">'
                   '1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1</matrix>')
            append('            <instance_geometry url="#geo%d"><bind_material>'
                   '<technique_common><instance_material symbol="mat%d" target="#mat%d"/>'
                   '</technique_common></bind_material></instance_geometry>' % (mid, m["material"], m["material"]))
            append('          </node>')
        append('        </node>')
    append('      </node>')
    append('    </visual_scene>')
    append('  </library_visual_scenes>')
    append('  <scene><instance_visual_scene url="#Scene"/></scene>')
    append('</COLLADA>')

    path = os.path.join(outdir, base + ".dae")
    with open(path, "w", encoding="utf8") as f:
        f.write("\n".join(L))
    return base + ".dae"


# ------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcw")
    ap.add_argument("--outdir", default=".")
    ap.add_argument("--format", default="dae", choices=["dae", "gltf"])
    ap.add_argument("--materials", default=None, metavar="JSON",
                    help="material config: texture per model id")
    ap.add_argument("--guess-materials", action="store_true",
                    help="assign textures to models by file order")
    ap.add_argument("--auto-materials", action="store_true",
                    help="baseline: big chunks -> world ground atlas (largest texture), tiny props v<20 -> gray")
    ap.add_argument("--write-material-map", action="store_true",
                    help="write materials.<w>.json skeleton + csv report")
    args = ap.parse_args()

    data = open(args.pcw, "rb").read()
    base = os.path.splitext(os.path.basename(args.pcw))[0]
    outdir = args.outdir
    os.makedirs(outdir, exist_ok=True)

    images = extract_textures(data, outdir)
    scene = build_scene(data)
    assign_model_ids(scene)

    if args.write_material_map:
        cfg_path, csv_path = write_material_map(scene, images, outdir, base)
        print("material map: %s\nreport:       %s" % (cfg_path, csv_path))
        print("models: %d  meshes: %d  (assign a texture per model, then re-run with --materials)"
              % (len(scene["models"]), len(scene["meshes"])))
        return 0

    cfg = None
    if args.materials:
        cfg = json.load(open(args.materials, encoding="utf8"))
    resolve_materials(scene, images, cfg, guess=args.guess_materials,
                      auto=args.auto_materials)

    if args.format == "dae":
        out = write_dae(scene, images, outdir, base)
    else:
        out = write_gltf(scene, images, outdir, base)
    print("zones: %d  PCRD meshes: %d  models: %d  faces: %d  skipped bad: %d"
          % (len(scene["groups"]), len(scene["meshes"]), len(scene["models"]),
             scene["total_faces"], scene["skipped"]))
    print("textures: %d (.dds written)  ->  %s" % (len(images), out))
    return 0


if __name__ == "__main__":
    sys.exit(main())