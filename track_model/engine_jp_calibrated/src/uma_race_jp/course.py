"""赛道层：日服 courses.json（140 条）+ 官方 slope-table 231 段。

track_id 游戏值 = master race_course_set.race_track_id
（10001..10203），courses.json 已逐条带入；旧版 course_id//100
派生（101..117）全错位，2026-12-27 审计高危已删。"""
import json

from .params import DEFAULT_COURSES


class Course:
    def __init__(self, row):
        self.course_id = row["course_id"]
        self.track_id = int(row["race_track_id"])
        self.title = row.get("title", "")
        self.distance_m = float(row["distance_m"])
        self.surface = row.get("surface", "")
        self.venue = row.get("venue", "")
        self.rotation = row.get("rotation", "")
        # 小弯道标志 [实物] master race_course_set.tight_track
        # 并入 courses.json（72/140 条=1，1000局发动实测闭合）
        self.tight_track = int(row.get("tight_track", 0))
        self.segments = row.get("segments", [])
        self.corner_count = sum(1 for seg in self.segments
                                if "コーナー" in seg["name"])
        # 提速预计算: 分段可重叠(坡段附在直弯后), 原语义首匹配优先;
        # 按全部边界切区间, 每区间预演首匹配, 查询 bisect 保持等价
        bounds = sorted({0.0, self.distance_m} |
                        {float(s["from_m"]) for s in self.segments} |
                        {float(s["to_m"]) for s in self.segments})
        self._bounds = bounds
        self._iv_name, self._iv_corner, self._iv_straight = [], [], []
        for a in bounds:
            name = ""
            for seg in self.segments:
                if seg["from_m"] <= a < seg["to_m"]:
                    name = seg["name"]; break
            else:
                name = self.segments[-1]["name"] if self.segments else ""
            self._iv_name.append(name)
            self._iv_corner.append("コーナー" in name)
            self._iv_straight.append("直線" in name)
        straights = [seg["from_m"] for seg in self.segments
                     if "直線" in seg["name"]]
        self._final_straight = float(max(straights)) if straights \
            else self.distance_m
        from .slope import load_slopes
        self._slopes = load_slopes().get(self.course_id, ())

    def _seg_index(self, pos_m):
        import bisect
        i = bisect.bisect_right(self._bounds, pos_m) - 1
        return min(max(i, 0), len(self._bounds) - 1)

    def segment_at(self, pos_m):
        if not self.segments:
            return ""
        return self._iv_name[self._seg_index(pos_m)]

    def is_corner(self, pos_m):
        return bool(self.segments) and self._iv_corner[self._seg_index(pos_m)]

    def is_straight(self, pos_m):
        return bool(self.segments) and self._iv_straight[self._seg_index(pos_m)]


    def segment_flags(self, pos_m):
        if not self.segments:
            return "", False, False
        i = self._seg_index(pos_m)
        return self._iv_name[i], self._iv_corner[i], self._iv_straight[i]

    def final_straight_start_m(self):
        return self._final_straight

    def slope_at(self, pos_m):
        for start, end, per in self._slopes:
            if start <= pos_m < end:
                return float(per)
        return 0.0


def load_courses(path=None):
    with open(path or DEFAULT_COURSES, encoding="utf-8") as fh:
        doc = json.load(fh)
    return {row["course_id"]: Course(row) for row in doc["courses"]}
