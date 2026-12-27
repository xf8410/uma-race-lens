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
        self.segments = row.get("segments", [])
        self.corner_count = sum(1 for seg in self.segments
                                if "コーナー" in seg["name"])

    def segment_at(self, pos_m):
        for seg in self.segments:
            if seg["from_m"] <= pos_m < seg["to_m"]:
                return seg["name"]
        return self.segments[-1]["name"] if self.segments else ""

    def is_corner(self, pos_m):
        return "コーナー" in self.segment_at(pos_m)

    def is_straight(self, pos_m):
        return "直線" in self.segment_at(pos_m)

    def final_straight_start_m(self):
        """最终直道起点：最后一个直線段的 from_m（新潟1000m为0）。

        追比触发条件 [验证] 日服1000包：主簇触发距离率中位0.84、
        最小0.56，与各赛道最终直道起点分布一致；无直線段数据时
        返回总距离（不触发，不猜）。"""
        straights = [seg for seg in self.segments
                     if "直線" in seg["name"]]
        if not straights:
            return self.distance_m
        return float(max(seg["from_m"] for seg in straights))

    def slope_at(self, pos_m):
        """坡度百分比（正上坡/负下坡）：官方 slope-table，单位推断。"""
        from .slope import slope_per_at
        return slope_per_at(self.course_id, pos_m)


def load_courses(path=None):
    with open(path or DEFAULT_COURSES, encoding="utf-8") as fh:
        doc = json.load(fh)
    return {row["course_id"]: Course(row) for row in doc["courses"]}
