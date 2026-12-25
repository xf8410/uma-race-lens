"""自测：python3 validation/test_engine_rerun_first.py（合成回放包，不依赖真实数据）"""
import base64
import gzip
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "replay"))
import engine_rerun_first as er
from test_decoder import make_story


def make_package(n=5):
    frames = [(t * 1.0, [(min(t * 17.0, 1650.0), k * 555, 1700, 2000 - t * 10)
                         for k in range(n)]) for t in range(100)]
    scenario = make_story(frames, [(k, 95.0 + k / 10) for k in range(n)],
                          [(30.0, 3, (k, 200332, 30000, 0, 1 << k, 0)) for k in range(n)])
    rows = [{"FrameOrder": k + 1, "speed": 900, "stamina": 600, "pow": 700, "guts": 500,
             "wiz": 600, "running_style": k % 4 + 1, "Motivation": 3, "Popularity": k + 1,
             "proper_distance_mile": 7, "proper_ground_turf": 7,
             "skill_array": {"Array": [{"skill_id": 200332, "level": 1}]}} for k in range(n)]
    return {"race": {"course_set_id": 10602, "program_id": 1},
            "objects": [{"data": {
                "random_seed": 7, "season": 1, "weather": 1, "ground_condition": 1,
                "race_horse_data": {"Array": rows},
                "race_scenario": base64.b64encode(gzip.compress(scenario)).decode()}}]}


def test_interp():
    assert er.interp([0, 1, 3], [0, 10, 30], 2) == 20
    assert er.interp([0, 1], [5, 6], -1) == 5 and er.interp([0, 1], [5, 6], 9) == 6


def test_script_runs_end_to_end():
    with tempfile.TemporaryDirectory() as d:
        pkg, out = os.path.join(d, "pkg.json"), os.path.join(d, "out.json")
        with open(pkg, "w", encoding="utf-8") as f:
            json.dump(make_package(), f)
        info, rows, buf = er.load_package(pkg)
        dec = er.decode_real_scenario(buf)
        assert dec["results"][0]["rank"] == 1 and len(dec["frames"]) == 100
        horses, _ = er.build_horses(rows, info["single_mode"])
        assert horses[0]["distance_aptitude"][2] == "A" and len(horses[0]["skills"]) == 2
        subprocess.run([sys.executable, os.path.join(HERE, "engine_calib_second.py"),
                        "--package", pkg, "--out", out, "--seeds", "1", "--procs", "1",
                        "--only", "default"], check=True, capture_output=True)
        with open(out, encoding="utf-8") as f:
            result = json.load(f)
        assert len(result["variants"]["default"]["per_runner"]) == 5
        assert result["real"]["active_skill_events"] == 5


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
