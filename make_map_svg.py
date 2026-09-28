import csv

with open("brcamp_objects.csv", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

colors = {
    "Path_waypoint": "#00ff88",
    "Camera_dummy": "#88ccff",
    "Enemy_instance": "#ff4444",
    "World_prop": "#ffcc00",
    "Camera_barrier": "#00aaff",
    "Item_prop": "#ff00ff",
    "Camera_spline": "#ff8800",
    "WorldPropObj_model": "#cc9900",
    "Magic_target": "#ff88ff",
    "Door_barrier": "#0088ff",
    "Init_player": "#ffffff",
}

pts = []
for r in rows:
    if not r["pos_x"]:
        continue
    c = colors.get(r["semantics"], "#888888")
    pts.append((float(r["pos_x"]), float(r["pos_y"]), float(r["pos_z"]), c, r["semantics"], r["name"]))

minx = min(p[0] for p in pts)
maxx = max(p[0] for p in pts)
miny = min(p[1] for p in pts)
maxy = max(p[1] for p in pts)
rx, ry = maxx - minx, maxy - miny
scale = 1600.0 / max(rx, ry)
pad = 90

W = int(rx * scale) + pad * 2
H = int(ry * scale) + pad * 2


def px(x):
    return pad + (x - minx) * scale


def py(y):
    return pad + (y - miny) * scale


svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" style="background:#111">' % (W, H)]
svg.append('<text x="%d" y="20" fill="#fff">BrCamp top-down (X horiz, Y vert) - %d placed objects</text>' % (pad, len(pts)))
for x, y, z, c, sm, nm in pts:
    svg.append('<circle cx="%.1f" cy="%.1f" r="2.4" fill="%s" opacity="0.9">'
               '<title>%s (%s) x=%.2f y=%.2f z=%.2f</title></circle>' % (px(x), py(y), c, nm, sm, x, y, z))

ly = 40
for sm, c in sorted(colors.items(), key=lambda kv: -sum(1 for p in pts if p[4] == kv[0])):
    n = sum(1 for p in pts if p[4] == sm)
    if n == 0:
        continue
    svg.append('<rect x="%d" y="%d" width="12" height="12" fill="%s"/>' % (pad, ly, c))
    svg.append('<text x="%d" y="%d" fill="#ddd" font-size="12">%s (%d)</text>' % (pad + 18, ly + 11, sm, n))
    ly += 18

svg.append("</svg>")
open("brcamp_map.svg", "w", encoding="utf-8").write("\n".join(svg))
print("Wrote brcamp_map.svg (%dx%d)" % (W, H))
print("World extents: x [%.1f, %.1f]  y [%.1f, %.1f]" % (minx, maxx, miny, maxy))