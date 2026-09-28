import json
import struct
import sys


def find_script_blob(data):
    idx = data.find(b"Kill\x00Thaw\x00Dead\x00")
    return idx if idx >= 0 else None


def parse_hash_table(data, blob_start, max_pairs=20000):
    """Return [(offset, hash, value)] of the symbol table ending right before
    the name blob."""
    runs = []
    start = blob_start - 0x20000
    for shift in range(8):
        run = []
        prev = 0
        for off in range(start + shift, blob_start, 8):
            a, b = struct.unpack_from("<II", data, off)
            if 0x70000 < b < 0x90000 and b > prev:
                run.append((off, a, b))
                prev = b
            else:
                if len(run) >= 2:
                    runs.append(run)
                run = []
                prev = 0
        if len(run) >= 2:
            runs.append(run)
    if not runs:
        return []
    return max(runs, key=lambda r: -(blob_start - 14 - r[-1][0]) if r[-1][0] < blob_start else 0)


def collect_names(data, blob_start):
    names = []
    p = blob_start
    while p < len(data):
        e = data.find(b"\x00", p)
        if e < 0 or e - p > 300:
            break
        nm = data[p:e]
        if not (nm and all(32 <= c < 127 for c in nm)):
            break
        names.append((p, nm.decode("ascii", "replace")))
        p = e + 1
    return names


def parse_obj_records(data):
    objs = []
    pos = 0
    while True:
        i = data.find(b"OBJ\x00", pos)
        if i < 0:
            break
        rec = {"file_offset": i}
        klass = struct.unpack_from("<I", data, i + 4)[0]
        inst = struct.unpack_from("<I", data, i + 8)[0]
        rec["class"] = "0x%08X" % klass
        rec["instance"] = "0x%08X" % inst
        marker = data[i + 12 : i + 16]
        rec["marker"] = marker.hex(" ")
        fb = struct.unpack_from("<3I", data, i + 16)[0:3]
        rec["fields"] = ["0x%08X" % x for x in fb]
        floats = []
        for foff in range(i + 16, i + 96, 4):
            v = struct.unpack_from("<f", data, foff)[0]
            if v != v or abs(v) > 1.0e7:
                continue
            floats.append((foff, round(v, 4)))
        rec["floats"] = [[hex(f), v] for (f, v) in floats]
        sane = [v for _, v in floats if abs(v) < 1.0e5]
        rec["has_pos"] = len(sane) >= 3
        objs.append(rec)
        pos = i + 4
    return objs


def main():
    if len(sys.argv) < 2:
        print("usage: python level_parser.py <file.wad> [outdir]")
        return 1
    path = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else "."
    data = open(path, "rb").read()
    blob = find_script_blob(data)
    pairs = []
    report = {"file": path}
    if blob is not None:
        names = collect_names(data, blob)
        pairs = parse_hash_table(data, blob)
        report["name_blob_offset"] = hex(blob)
        report["name_count"] = len(names)
        report["hash_pair_count"] = len(pairs)
        with open(outdir.rstrip("/") + "/script_symbols.json", "w", encoding="utf8") as f:
            json.dump(
                {
                    "offset": hex(blob),
                    "names": [n for _, n in names],
                    "hash_table": [{"offset": hex(o), "hash": "0x%08X" % h, "value": v} for o, h, v in pairs],
                },
                f, ensure_ascii=False, indent=1,
            )
    else:
        report["name_blob_offset"] = None
    objs = parse_obj_records(data)
    report["obj_record_count"] = len(objs)
    classes = {}
    for o in objs:
        c = classes.setdefault(o["class"], {"count": 0, "with_pos": 0})
        c["count"] += 1
        if o["has_pos"]:
            c["with_pos"] += 1
    report["classes"] = {
        k: {"count": v["count"], "with_pos": v["with_pos"]}
        for k, v in sorted(classes.items(), key=lambda kv: -kv[1]["count"])
    }
    with open(outdir.rstrip("/") + "/level_entities.json", "w", encoding="utf8") as f:
        json.dump({"summary": report, "objects": objs}, f, ensure_ascii=False, indent=1)
    with open(outdir.rstrip("/") + "/level_report.txt", "w", encoding="utf8") as f:
        f.write("file: %s\n" % path)
        f.write("obj records: %d\n" % len(objs))
        f.write("names: %d\n" % report["name_count"])
        f.write("hash pairs: %d\n\n" % report["hash_pair_count"])
        f.write("classes:\n")
        for k, v in report["classes"].items():
            f.write("  %s: %d  (with position: %d)\n" % (k, v["count"], v["with_pos"]))
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())