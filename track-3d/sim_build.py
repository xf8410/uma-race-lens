#!/usr/bin/env python3
"""把逐帧引擎模拟叠加到3D赛道：东京2400(course 10606) 18匹。

引擎 samples(pos/speed/lane/order/blocked) + skill_events 嵌入单文件HTML，
马的位置按 pos 沿官方 an_pos 中心线插值、lane(米,0-18) 作横向偏移。
模型内模拟，非真实比赛；逐帧真实样本仍为零，探针数据到手后同一管线可换真实回放。
"""
import gzip, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine import simulate

COURSE_ID, SEED = 10606, 42
CURVE = "an_pos_race10006_00_2400_00_0_0"  # 双变体之一(_0坡向倾向,未消歧,见TRACK-3D-ALL.md)

def horses18():
    # 逃2 先5 差6 追5；属性/技能为演示构筑(真实skill id+内联),非真实马娘
    styles = [1,1, 2,2,2,2,2, 3,3,3,3,3,3, 4,4,4,4,4]
    names = ["逃A","逃B","先C","先D","先E","先F","先G","差H","差I","差J","差K","差L","差M","追N","追O","追P","追Q","追R"]
    out = []
    for i,(n,s) in enumerate(zip(names,styles)):
        sp = 1240 + (i*37) % 170
        st = 980 + (i*53) % 140
        pw = 950 + (i*61) % 220
        gu = 480 + (i*47) % 260
        wz = 700 + (i*71) % 450
        skills = []
        if i % 3 == 0: skills.append({"id": 10091})
        if i % 3 == 1: skills.append({"id": 10071})
        if i % 4 == 2:
            skills.append({"name":"终盘加速(内联)","condition":"phase>=2&order_rate>50",
                           "duration":3.0,"effects":[{"type":22,"value":4500},{"type":27,"value":2500}]})
        if i % 5 == 3:
            skills.append({"name":"回复(内联)","condition":"phase_random==1","duration":0,
                           "effects":[{"type":9,"value":550}]})
        if i % 4 == 0:
            skills.append({"name":"直线加速(内联)","condition":"phase>=2&corner==0",
                           "duration":3.0,"effects":[{"type":22,"value":4000}]})
        out.append({"name":n,"style":s,
                    "stats":{"speed":sp,"stamina":st,"power":pw,"guts":gu,"wiz":wz},
                    "skills":skills})
    return out

def main():
    hs = horses18()
    r = simulate({"course_id":COURSE_ID,"sample_every_ticks":3}, hs, seed=SEED)
    with gzip.open(ROOT/"data/course-official/an_pos-curves.json.gz","rt") as f:
        c = json.load(f)[CURVE]
    pts = [[round(c["x"][i],1),round(c["y"][i],2),round(c["z"][i],1)]
           for i in range(0,len(c["x"]),4)]
    if pts[-1] != [round(c["x"][-1],1),round(c["y"][-1],2),round(c["z"][-1],1)]:
        pts.append([round(c["x"][-1],1),round(c["y"][-1],2),round(c["z"][-1],1)])
    seg = {x["course_id"]:x for x in json.loads(
        (ROOT/"data/course-official/course-segments.json").read_text())["courses"]}[COURSE_ID]
    payload = {
        "meta": r["meta"], "curve_name": CURVE, "pts": pts,
        "corners": seg.get("corners",[]), "slopes": seg.get("slopes",[]),
        "horses": [{"name":h["name"],"style":h["style"]} for h in hs],
        "samples": [{"t":s["time"],
                     "h":[[x["pos"],x["speed"],x["lane"],x["order"],1 if x["blocked"] else 0]
                          for x in s["horses"]]} for s in r["samples"]],
        "events": [{"t":e["time"],"pos":e["pos"],"horse":e["horse"],
                    "skill":e.get("skill",e["type"]),"effective":e.get("effective"),
                    "benefit_m":e.get("benefit_m")} for e in r["skill_events"]],
        "rankings": r["rankings"],
    }
    tpl = (pathlib.Path(__file__).parent/"sim_template.html").read_text()
    html = tpl.replace("__DATA__", json.dumps(payload,ensure_ascii=False,separators=(",",":")))
    out = pathlib.Path(__file__).parent/"sim-tokyo2400.html"
    out.write_text(html)
    print("samples",len(payload["samples"]),"events",len(payload["events"]),
          "pts",len(pts),"html KB",len(html)//1024)
    for x in r["rankings"]:
        print(x["rank"],x["name"],"style",x["style"],x["time"],"gap",x["gap_bashin"],"skills",x["skills_fired"])

if __name__ == "__main__":
    main()
