#!/usr/bin/env python3
"""入口：python3 simulate.py --demo [--seed N] [--course-id ID] [--json out.json]
也可 import: from engine import simulate; simulate(race_config, horses, seed)"""
import argparse, json, sys
from engine import simulate

def demo_horses():
    # 9 人：逃1 先3 差3 追2；技能混用 masterdb 真实 id 与内联定义
    base = [
        ("逃A", 1, 1250, 950, 1000, 600, 900, [{"id": 10091}]),
        ("先B", 2, 1300, 900, 1050, 550, 1000, [{"id": 10071}]),
        ("先C", 2, 1280, 920, 980, 500, 850,
         [{"name": "直线加速(内联)", "condition": "phase>=2&corner==0",
           "duration": 3.0, "effects": [{"type": 22, "value": 4000}]}]),
        ("先D", 2, 1260, 880, 1100, 700, 700, []),
        ("差E", 3, 1350, 900, 1080, 600, 950, [{"id": 10081}]),
        ("差F", 3, 1330, 860, 1020, 520, 800,
         [{"name": "中盘速度(内联)", "condition": "distance_rate>=50&order_rate>50",
           "duration": 4.8, "effects": [{"type": 27, "value": 3500}]}]),
        ("差G", 3, 1310, 940, 950, 480, 1100,
         [{"name": "回复(内联)", "condition": "phase_random==1", "duration": 0,
           "effects": [{"type": 9, "value": 550}]}]),
        ("追H", 4, 1380, 920, 1150, 650, 900,
         [{"name": "终盘加速(内联)", "condition": "phase>=2&order_rate>50",
           "duration": 3.0, "effects": [{"type": 22, "value": 4500},
                                        {"type": 27, "value": 2500}]}]),
        ("追I", 4, 1360, 890, 1000, 560, 750, []),
    ]
    return [{"name": n, "style": s,
             "stats": {"speed": sp, "stamina": st, "power": pw, "guts": gu, "wiz": wz},
             "skills": sk} for n, s, sp, st, pw, gu, wz, sk in base]

def main():
    ap = argparse.ArgumentParser(description="赛马娘逐帧赛道模拟器")
    ap.add_argument("--demo", action="store_true", help="跑 9 人演示一场")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--course-id", type=int, default=10602, help="默认东京芝1600")
    ap.add_argument("--distance", type=float, default=None)
    ap.add_argument("--json", default=None, help="完整结果 JSON 输出路径")
    args = ap.parse_args()
    if not args.demo:
        ap.print_help(); return 1
    cfg = {"course_id": args.course_id}
    if args.distance:
        cfg = {"distance": args.distance}
    result = simulate(cfg, demo_horses(), seed=args.seed)
    m = result["meta"]
    print(f"赛道: {m['course_title']} [{m['course_source']}] 距离={m['distance']:.0f}m "
          f"基准速度={m['base_speed']} seed={m['seed']}")
    print(f"参数: {m['param_source']}\n技能库: {m['skill_db_source']}")
    print(f"{'名次':<4}{'马娘':<6}{'跑法':<4}{'用时(s)':<10}{'差距(s)':<9}{'马身':<7}"
          f"{'剩余HP':<16}{'冲刺':<22}{'焦躁':<5}{'技能'}")
    style_name = {1: "逃", 2: "先", 3: "差", 4: "追"}
    for r in result["rankings"]:
        spurt = (f"{r['spurt']['speed']}m/s@{r['spurt']['start_pos']}m"
                 f"{'(最大)' if r['spurt']['max_spurt'] else ''}") if r["spurt"] else "-"
        print(f"{r['rank']:<4}{r['name']:<6}{style_name[r['style']]:<4}"
              f"{r['time']:<10}{r['gap_sec']:<9}{r['gap_bashin']:<7}"
              f"{r['hp_left']}/{r['hp_max']:<10}{spurt:<22}"
              f"{'是' if r['temptation'] else '-':<5}{r['skills_fired']}")
    print("\n技能/焦躁事件:")
    for e in result["skill_events"]:
        print(f"  t={e['time']:>7}s pos={e['pos']:>8}m {e['order']}位 {e['horse']} "
              f"{e.get('skill', e['type'])} {e.get('effects', '')}")
    print(f"\n逐帧抽样: {len(result['samples'])} 个采样点(1s/个)")
    if m["stub_hits"]:
        print("STUB 命中:", ", ".join(m["stub_hits"]))
    if args.json:
        json.dump(result, open(args.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("完整 JSON ->", args.json)
    return 0

if __name__ == "__main__":
    sys.exit(main())
