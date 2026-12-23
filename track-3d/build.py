#!/usr/bin/env python3
"""Build all-course 3D gallery from official an_pos curves.

Mapping rule (validated on 74 bidirectionally-unique courses, 74/74):
  an_pos_race{track}_00_{distance}_{ground-1}_{inout-1}_{variant}
  ground: 1=turf 2=dirt ; inout from race_course_set.
Result: 121 unique / 17 two-variant (last suffix 0|1, semantics unverified)
        / 2 no curve (11201, 11202 Longchamp 1000/1400).
Ambiguous courses show BOTH variants labelled, never asserted as one.
"""
import json, gzip, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = pathlib.Path(__file__).resolve().parent

courses = json.loads((DATA / "courses.json").read_text())["courses"]
seg = {c["course_id"]: c for c in json.loads((DATA / "course-official/course-segments.json").read_text())["courses"]}
idx = json.loads((DATA / "course-official/an_pos-index.json").read_text())["entries"]
with gzip.open(DATA / "course-official/an_pos-curves.json.gz", "rt") as f:
    curves_raw = json.load(f)

def downsample(name, step=8):
    c = curves_raw[name]
    pts = []
    n = len(c["x"])
    for i in range(0, n, step):
        pts.append([round(c["x"][i], 1), round(c["y"][i], 2), round(c["z"][i], 1)])
    if (n - 1) % step:
        pts.append([round(c["x"][-1], 1), round(c["y"][-1], 2), round(c["z"][-1], 1)])
    return pts

VENUE_ZH = {"札幌":"札幌","函館":"函馆","新潟":"新潟","福島":"福岛","中山":"中山","東京":"东京","中京":"中京","京都":"京都","阪神":"阪神","小倉":"小仓","大井":"大井","川崎":"川崎","船橋":"船桥","盛岡":"盛冈","ロンシャン":"隆尚","サンタアニタパーク":"圣安妮塔公园","デルマー":"德尔马"}
SURFACE_ZH = {"芝":"草地","ダート":"泥地"}
ROTATION_ZH = {"左回り":"左转","右回り":"右转","右回り（外）":"右转（外圈）","右回り（内）":"右转（内圈）","左回り（内）":"左转（内圈）","左回り（外）":"左转（外圈）","直線":"直线","右回り（外→内）":"右转（外圈→内圈）"}

out_courses, curve_pts, mapping = [], {}, []
for c in courses:
    cid = c["course_id"]
    s = (seg.get(cid) or {}).get("race_course_set")
    matches = []
    if s:
        matches = [e for e in idx
                   if e["track_id"] == s["race_track_id"]
                   and e["suffix_distance"] == s["distance"]
                   and e["suffix_fields"][2] == s["ground"] - 1
                   and e["suffix_fields"][3] == s["inout"] - 1]
    status = "unique" if len(matches) == 1 else ("variant" if len(matches) > 1 else "none")
    names = [e["name"] for e in matches]
    for nm in names:
        if nm not in curve_pts:
            curve_pts[nm] = downsample(nm)
    sg = seg.get(cid) or {}
    venue_zh = VENUE_ZH.get(c["venue"], c["venue"])
    surface_zh = SURFACE_ZH.get(c["surface"], c["surface"])
    title_zh = f"{venue_zh}赛场 {c['distance_m']}m（{surface_zh}）"
    out_courses.append({
        "id": cid, "title": c["title"], "title_zh": title_zh,
        "venue": c["venue"], "venue_zh": venue_zh,
        "surface": c["surface"], "surface_zh": surface_zh,
        "dist": c["distance_m"], "rotation": c["rotation"],
        "rotation_zh": ROTATION_ZH.get(c["rotation"], c["rotation"]), "status": status,
        "curves": names,
        "corners": sg.get("corners", []), "slopes": sg.get("slopes", []),
        "races": [r["name"] for r in c.get("races", [])][:6],
    })
    mapping.append({"course_id": cid, "title": c["title"], "title_zh": title_zh, "status": status, "curves": names})

payload = {"courses": out_courses, "curves": curve_pts}
(OUT / "mapping.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=1))

template = (OUT / "template.html").read_text()
html = template.replace("__DATA__", json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
(OUT / "index.html").write_text(html)
from collections import Counter
print(Counter(c["status"] for c in out_courses), "curves embedded", len(curve_pts),
      "html KB", len(html) // 1024)
