"""命令行演示：python -m uma_race_jp.cli --course 10602 --seed 42"""
import argparse

from .course import load_courses
from .horse import HorseSpec
from .params import Params
from .skills import load_skills
from .experimental_conserve_solver import simulate  # 校准版入口（候选默认开，变道默认关）

_DEMO_STATS = (1800, 1200, 1200, 1000, 1200)  # 演示面板，非游戏参数
_DEMO_STYLES = (1, 2, 2, 3, 3, 4, 2, 3, 4)


def main():
    parser = argparse.ArgumentParser(description="日服赛道模拟器演示")
    parser.add_argument("--course", type=int, default=10602)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    params = Params.load()
    course = load_courses()[args.course]
    specs = [HorseSpec(name=f"马{i + 1}", style=style,
                       speed=_DEMO_STATS[0], stamina=_DEMO_STATS[1],
                       power=_DEMO_STATS[2], guts=_DEMO_STATS[3],
                       wisdom=_DEMO_STATS[4])
             for i, style in enumerate(_DEMO_STYLES)]
    result = simulate(params, course, specs, seed=args.seed,
                      skill_table=load_skills())
    print(f"{course.title} 距离{course.distance_m:.0f}m "
          f"参数版本{result['params_version']}")
    for row in result["results"]:
        print(f"{row['order']}位 {row['name']} "
              f"{row['finish_time_s']:.3f}秒 剩余体力{row['hp_left']:.0f}")


if __name__ == "__main__":
    main()
