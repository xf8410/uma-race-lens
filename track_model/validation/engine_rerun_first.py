"""真实回放包的读取与指标（供 engine_calib_second.py 使用）。

支持的输入 JSON：
  1. 回放解码器的输入结构 {"objects": [{"data": {race_scenario, race_horse_data, …}}]}，
     可另带 {"race": {"course_set_id": …, "program_id": …}}，有 program_id 即养成比赛；
  2. 采集包 {"data": {"race_result_info": {race_scenario, random_seed, …}, 马匹面板列表}}。
scenario 布局：国服 story 布局由 replay/decoder.py 解（已用国服真实回放核对）；
日服新版布局按 engine_calib_second 既有的事件偏移读取，帧起点靠时刻/距离单调性
判定，判定不唯一即报错。仓内没有日服样本，该分支未经真实包验证。
"""
import base64
import gzip
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "replay"))
import decoder  # noqa: E402

DEFAULT_PKG = os.path.join(ROOT, "data", "real-package.json")  # 含账号信息，不入仓
FORBIDDEN_SUBSTRINGS = ("viewer_id", "trainer_name", "owner_name", "card_id")
# 养成比赛全员五维各 +400（paramdefine Global.SingleModeAdd*），在 1200 折半与干劲
# 之后相加；国服养成回放首帧体力 2946 匹次中 93% 按此式误差 <2。用常驻全属性技能表达。
SINGLE_MODE_BONUS = {"name": "养成比赛属性加成", "condition": "always==1", "duration": -1,
                     "effects": [{"type": 32, "value": 400 * 10000}]}
APTITUDE = {i + 1: g for i, g in enumerate("GFEDCBAS")}


def interp(xs, ys, x):
    """线性插值，区间外取端点。xs 须不减。"""
    if x <= xs[0]:
        return ys[0]
    for (x0, y0), (x1, y1) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
        if x <= x1:
            return y1 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return ys[-1]


def _find_horses(node):
    if isinstance(node, list):
        if node and isinstance(node[0], dict) and "skill_array" in node[0] and "stamina" in node[0]:
            return node
    elif isinstance(node, dict):
        node = list(node.values())
    else:
        return None
    for v in node:
        found = _find_horses(v)
        if found:
            return found
    return None


def load_package(path):
    """-> (比赛条件 dict, 马匹面板列表（按闸位）, scenario 字节)。"""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if "objects" in doc:
        info = next(o["data"] for o in doc["objects"] if "race_scenario" in o.get("data", {}))
        race = doc.get("race", {})
        info = dict(info, course_id=race.get("course_set_id"),
                    single_mode=bool(race.get("program_id")))
        horses = info["race_horse_data"]["Array"]
    else:
        info = doc["data"]["race_result_info"]
        horses = _find_horses(doc["data"])
    if not horses:
        raise ValueError("包内没有马匹面板（五维/技能），无法重跑")
    horses = sorted(horses, key=lambda h: h.get("frame_order", h.get("FrameOrder")))
    return info, horses, gzip.decompress(base64.b64decode(info["race_scenario"]))


def build_horses(rows, single_mode=False):
    """面板 -> (引擎 horses, 构成摘要)。名字只用 runner<序号>，不带个人信息。"""
    horses, composition = [], []
    for k, h in enumerate(rows):
        def get(name, alt=None):
            return h[name] if name in h else h.get(alt)
        apt = lambda key: APTITUDE.get(h.get(key), "A")
        skills = h["skill_array"]
        skills = skills["Array"] if isinstance(skills, dict) else skills
        stats = {"speed": h["speed"], "stamina": h["stamina"], "power": h["pow"],
                 "guts": h["guts"], "wiz": h["wiz"]}
        motivation = get("motivation", "Motivation") or 3
        horses.append({
            "name": f"runner{k}", "style": h["running_style"], "stats": stats,
            "motivation": motivation, "gate": k + 1, "post_number": k + 1,
            "popularity": get("popularity", "Popularity") or k + 1,
            "chara_id": get("chara_id", "CharaId"),
            "distance_aptitude": {i: apt(f"proper_distance_{n}") for i, n in
                                  enumerate(("short", "mile", "middle", "long"), 1)},
            "ground_aptitude": {1: apt("proper_ground_turf"), 2: apt("proper_ground_dirt")},
            "running_style_aptitude": {i: apt(f"proper_running_style_{n}") for i, n in
                                       enumerate(("nige", "senko", "sashi", "oikomi"), 1)},
            "skills": [{"id": s["skill_id"], "level": s.get("level", 1)} for s in skills]
            + ([dict(SINGLE_MODE_BONUS)] if single_mode else [])})
        composition.append({"runner_index": k, "style": h["running_style"],
                            "stats": stats, "motivation": motivation})
    return horses, composition


def _frames(buf, start, count, size, n):
    out = []
    for i in range(count):
        o = start + i * size
        out.append((struct.unpack_from("<f", buf, o)[0],
                    [struct.unpack_from("<fHHHBb", buf, o + 4 + k * 12) for k in range(n)]))
    return out


def _plausible(frames):
    times = [t for t, _ in frames]
    if times[0] != 0 or any(b <= a for a, b in zip(times, times[1:])):
        return False
    return all(0 <= a[k][0] <= b[k][0] + 1e-3 < 6000 for (_, a), (_, b)
               in zip(frames, frames[1:]) for k in range(len(a)))


def decode_real_scenario(buf):
    """-> {"frames": [(秒, [(pos, lane, speed_raw, hp, e, blocked)…])…],
           "results": [{rank, sim_time}], "events": 仅 story 布局，否则 None}"""
    words = [struct.unpack_from("<I", buf, i * 4)[0] for i in range(10)]
    n = words[3]
    if words[8] == 4 + n * 12:
        out = decoder.decode_scenario(buf)
        frames = [(f["time_sec"], [(h["pos_m"], h["lane_raw"], h["speed_raw"], h["hp_raw"],
                                    h["e_raw"], h["blocked_by_raw"]) for h in f["horses"]])
                  for f in out["frames"]]
        results = [{"rank": r["rank0"] + 1, "sim_time": r["finish_time_sim_sec"]}
                   for r in out["results"]]
        return {"frames": frames, "results": results, "events": out["events"]}
    count, size = words[6], words[7]
    if size != 4 + n * 12:
        raise decoder.DecodeError(f"未知 scenario 布局: words={words}")
    fits = [f for f in (_frames(buf, s, count, size, n) for s in (32, 36, 40)) if _plausible(f)]
    if len(fits) != 1:
        raise decoder.DecodeError(f"日服布局帧起点无法唯一判定（候选 {len(fits)} 个）")
    off, results = 40 + count * size + 32, []
    for _ in range(n):
        results.append({"rank": struct.unpack_from("<I", buf, off)[0] + 1,
                        "sim_time": struct.unpack_from("<f", buf, off + 27)[0]})
        off += 31 + 8 + struct.unpack_from("<I", buf, off + 35)[0] * 5
    return {"frames": fits[0], "results": results, "events": None}


def real_metrics(dec, checkpoints):
    frames, results = dec["frames"], dec["results"]
    times = [t for t, _ in frames]
    n = len(results)
    column = lambda k, i: [hs[k][i] for _, hs in frames]
    per = []
    for k, r in enumerate(results):
        blocked = [i for i, (_, hs) in enumerate(frames) if hs[k][5] >= 0]
        hp = column(k, 3)
        per.append({
            "runner_index": k, "rank": r["rank"], "sim_time": round(r["sim_time"], 3),
            "hp_initial": hp[0], "hp_at_finish_interp": round(interp(times, hp, r["sim_time"]), 1),
            "speed_peak_mps": max(column(k, 2)) / 100.0, "blocked_frames": len(blocked),
            "blocked_sec_est": round(sum(times[i + 1] - times[i] for i in blocked
                                         if i + 1 < len(times)), 2)})
    curves = {}
    for cp in checkpoints:
        at = lambda i, k: interp(times, column(k, i), cp)
        curves[str(cp)] = {
            "leader_pos": round(max(at(0, k) for k in range(n)), 1),
            "hp_mean": round(sum(at(3, k) for k in range(n)) / n, 1),
            "speed_mean": round(sum(at(2, k) for k in range(n)) / n / 100.0, 2)}
    return {"per_runner": per, "curves": curves}
