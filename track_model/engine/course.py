"""赛道几何：优先 data/courses.json（140 条，segments 含直線/コーナー/坂），
无几何时用内置东京1600简化赛道兜底并标注 STUB。

course_id 即 race_course_set.id；技能条件 track_id 的游戏值是
race_course_set.race_track_id（10001..10203），装载时一并带入
（research/CONDITION-KEYS.md §4.2：旧版 ctx 给 course_id//100 全错位）。"""
import json, os, re

# STUB 兜底：东京芝1600 简化分段（近似 courses.json 中 10602 的结构，手写近似值）
STUB_TOKYO_1600 = {
    "course_id": 10602, "race_track_id": 10006, "turn": 2, "tight_track": 0,
    "title": "東京レース場 1600m（芝）[STUB内置简化]",
    "distance_m": 1600, "venue": "東京", "surface": "芝", "stub": True,
    "segments": [
        {"name": "直線2", "from_m": 0, "to_m": 550},
        {"name": "コーナー3", "from_m": 550, "to_m": 825},
        {"name": "コーナー4", "from_m": 825, "to_m": 1075},
        {"name": "直線1", "from_m": 1075, "to_m": 1600},
        {"name": "上り坂", "from_m": 1150, "to_m": 1300},
    ],
}
_CANDIDATES = [os.path.join(os.path.dirname(__file__), "..", "data", "courses.json")]
_COURSE_SET_CANDIDATES = [
    os.path.join(os.path.dirname(__file__), "..", "data", "master-cdn", "race_course_set.json"),
    os.path.join(os.path.dirname(__file__), "..", "data", "master", "race_course_set.json"),
]
_COURSE_SET_MAP = None
_SLOPE_TABLE = None

def _slope_table():
    """course_id -> [(from_m,to_m,slope_percent)]，官方 courseeventparam
    type11 坡段（data/course-official/slope-table.json，231 段/87 赛道）。
    slope_percent = slope_raw/10000：raw 仅 ±10000/15000/20000，
    MasterInt2Float 精度 0.0001（IL2CPP RaceUtilMath 常量）与
    CourseSlope.SlopePer(float) 字段相容；分母仍属推断，见
    engine/STUB-CLEARANCE.md S-05。文件缺失返回空表（回退恒定坡度）。"""
    global _SLOPE_TABLE
    if _SLOPE_TABLE is None:
        _SLOPE_TABLE = {}
        path = os.path.join(os.path.dirname(__file__), "..", "data",
                            "course-official", "slope-table.json")
        if os.path.isfile(path):
            try:
                for r in json.load(open(path, encoding="utf-8"))["rows"]:
                    _SLOPE_TABLE.setdefault(int(r["course_id"]), []).append(
                        (float(r["from_m"]), float(r["to_m"]),
                         float(r["slope_percent_candidate"])))
            except Exception:
                _SLOPE_TABLE = {}
    return _SLOPE_TABLE

def _course_set_map():
    """race_course_set.id -> 行（缓存；文件缺失返回空表）。条件变量
    track_id/rotation/is_tight_track 的游戏值均出自此表（master 实物）。"""
    global _COURSE_SET_MAP
    if _COURSE_SET_MAP is None:
        _COURSE_SET_MAP = {}
        for p in _COURSE_SET_CANDIDATES:
            if os.path.isfile(p):
                try:
                    for r in json.load(open(p, encoding="utf-8")):
                        _COURSE_SET_MAP[int(r["id"])] = r
                    break
                except Exception:
                    _COURSE_SET_MAP = {}
    return _COURSE_SET_MAP

class Course:
    def __init__(self, raw, source):
        self.raw, self.source = raw, source
        self.distance = float(raw.get("distance_m") or raw.get("distance") or 1600)
        self.course_id = raw.get("course_id", 0)
        # 条件变量 track_id 的游戏值；内联 course 可自带 race_track_id/track_id，
        # 否则按 course_id 查 race_course_set；查不到为 None（ctx 不提供该键，
        # 求值记 stub_hits，不猜值）
        _tid = raw.get("race_track_id", raw.get("track_id"))
        _cs = _course_set_map().get(int(self.course_id or 0), {})
        self.race_track_id = (int(_tid) if _tid is not None
                              else (int(_cs["race_track_id"]) if _cs.get("race_track_id") is not None else None))
        # rotation 条件值[推断]=race_course_set.turn（1右/2左，东京10602 turn=2=左回
        # 与 courses.json rotation=左回り吻合；turn=4 的2条赛道原样暴露）；
        # is_tight_track=race_course_set.tight_track 同名字段（0/1）。
        _turn = raw.get("turn", raw.get("rotation_value", _cs.get("turn")))
        self.turn = int(_turn) if _turn is not None else None
        _tight = raw.get("tight_track", raw.get("is_tight_track", _cs.get("tight_track")))
        self.tight_track = int(_tight) if _tight is not None else None
        self.title = raw.get("title", f"{self.distance:.0f}m")
        self.stub = bool(raw.get("stub"))
        self.corners, self.straights, self.slopes = [], [], []
        self.straight_types = []  # (from,to,number): 直線1=正面/直線2=向正面[S-24推断]
        # slopes: (from,to,sign,grade_percent|None)；grade 为官方坡度数值
        # 候选（slope_raw/10000），None 时物理层回退恒定 1.5%（S-05）
        for s in raw.get("segments", []):
            name, a, b = s.get("name", ""), float(s["from_m"]), float(s["to_m"])
            m = re.search(r"コーナー\s*(\d+)", name)
            if m:
                self.corners.append((a, b, int(m.group(1))))
            elif "直線" in name or "直" in name:
                self.straights.append((a, b))
                _sm = re.search(r"直線\s*(\d+)", name)
                self.straight_types.append(
                    (a, b, int(_sm.group(1)) if _sm else 0))
            _grade = s.get("slope_percent", s.get("slope_grade"))
            if "上り坂" in name or "上坡" in name:
                self.slopes.append((a, b, 1, float(_grade) if _grade is not None else None))
            elif "下り坂" in name or "下坡" in name:
                self.slopes.append((a, b, -1, float(_grade) if _grade is not None else None))
        # 官方坡度表按 course_id 补数值（段界与 courses.json 139/139 精确
        # 一致，course-official/REPORT.md）；无 courses 坡段时以官方段为准
        _official = _slope_table().get(int(self.course_id or 0))
        if _official:
            if self.slopes:
                self.slopes = [
                    (a, b, sign,
                     grade if grade is not None else next(
                         (g for x, y, g in _official
                          if abs(x - a) < 0.01 and abs(y - b) < 0.01), None))
                    for a, b, sign, grade in self.slopes]
            else:
                self.slopes = [(a, b, 1 if g > 0 else -1, g)
                               for a, b, g in _official]
        self.corners.sort(); self.straights.sort()
        # 最终弯道 = 距终点最近的弯道段
        self.final_corner = self.corners[-1] if self.corners else None
        # 最终直线 = 最后弯道结束之后（无弯道则全程）
        self.last_straight_from = self.final_corner[1] if self.final_corner else 0.0

    def corner_at(self, pos):
        """返回弯道编号，0=非弯道（直线/切线不区分，STUB）。"""
        for a, b, n in self.corners:
            if a <= pos < b:
                return n
        return 0

    def straight_type_at(self, pos):
        """straight_front_type 条件值[S-24]: 当前直线编号（直線1/2/3），
        非直线段 0。依据: 4 项全 ==2 且技能描述全为「向正面」
        （master-cdn text_data），courses.json 直線2 位于弯道3/4 之前
        的对侧直线、直線1 为终点正面直线（含跨圈段）；IL2CPP
        CourseStraight.frontType/FrontTypeNumber 字段存在但枚举体不在
        切片内，编号映射为强推断，见 engine/STUB-CLEARANCE2.md。"""
        for a, b, n in self.straight_types:
            if a <= pos < b:
                return n
        return 0

    def slope_at(self, pos):
        for a, b, sign, *_ in self.slopes:
            if a <= pos < b:
                return sign
        return 0

    def slope_grade_at(self, pos):
        """坡度数值（%，带符号）；无官方数值时 None（调用方回退）。"""
        for a, b, sign, grade in self.slopes:
            if a <= pos < b:
                return grade
        return None

    def is_finalcorner(self, pos):
        return bool(self.final_corner and pos >= self.final_corner[0])

    def is_last_straight(self, pos):
        return pos >= self.last_straight_from and self.corner_at(pos) == 0

def load_course(config):
    """config: {course_id} 或 {distance, venue?} 或 {course:{...}} 或 {}。
    返回 Course；找不到几何 -> STUB 东京1600（距离按 config.distance 缩放分段）。
    trusted_course_manifest 为显式 opt-in；启用后禁止内联覆盖和任何回退。"""
    if "trusted_course_manifest" in config:
        if isinstance(config.get("course"), dict):
            raise ValueError("trusted_course_manifest and config.course are mutually exclusive")
        manifest_path = config.get("trusted_course_manifest")
        if not manifest_path:
            raise ValueError("trusted_course_manifest must be a non-empty path")
        if config.get("course_id") is None:
            raise ValueError("trusted_course_manifest requires course_id")
        from .trusted_course import load_trusted_course
        return load_trusted_course(manifest_path, int(config["course_id"]))
    if isinstance(config.get("course"), dict):
        return Course(config["course"], "config.course(inline)")
    rows = None
    for p in _CANDIDATES:
        if os.path.isfile(p):
            try:
                data = json.load(open(p, encoding="utf-8"))
                rows = data["courses"] if isinstance(data, dict) else data
                break
            except Exception:
                rows = None
    if rows:
        cid, dist, venue = config.get("course_id"), config.get("distance"), config.get("venue")
        hit = None
        if cid:
            hit = next((r for r in rows if r.get("course_id") == cid), None)
        if hit is None and dist:
            cands = [r for r in rows if r.get("distance_m") == dist]
            if venue:
                cands = [r for r in cands if venue in (r.get("venue", "") + r.get("title", ""))] or cands
            hit = cands[0] if cands else None
        if hit:
            return Course(hit, f"courses.json:{hit.get('course_id')}")
    stub = json.loads(json.dumps(STUB_TOKYO_1600))
    dist = float(config.get("distance") or 1600)
    if dist != 1600:  # 按比例缩放分段，仅兜底
        k = dist / 1600.0
        stub["distance_m"] = dist
        stub["segments"] = [{**s, "from_m": s["from_m"] * k, "to_m": s["to_m"] * k}
                            for s in stub["segments"]]
        stub["title"] += f" scaled->{dist:.0f}m"
    return Course(stub, "STUB-builtin-tokyo1600")
