#!/usr/bin/env python3
"""722 official visual race-course resource path formulas.

Static sample: JP Android 722 / 2.34.0, libil2cpp_722.so
SHA-256 beb7a3850ce3669b1770f9d1be6e8302aa81c5354d6bf06e6aeb59037077e271.

Recovered from real ARM64 method bodies, not Cpp2IL's broken argument list:
  ResourcePath.GetCoursePath         RVA 0x85869cc (3 params)
  ResourcePath.GetCourseGrassFurPath RVA 0x8586c7c (3 params)
  ResourcePath.GetCourseGatePath     RVA 0x8586f70 (3 params)
  ResourcePath.GetCoursePath         RVA 0x8587170 (2 params, Time overload)

GetCoursePath(raceTrackId, resourceId, isDivide):
  format array = [raceTrackId, 0, 0, resourceId]
GetCourseGrassFurPath(raceTrackId, resourceId, isDivide):
  format array = [raceTrackId, 0, 1, resourceId]
Both use folder race{track}_0000; the third format value distinguishes the
base prefab (0000) from the grass-fur prefab (0001).  isDivide appends `_divide`.

CourseEnvParam.MakeID(season, weather, time, subWeather=0):
  sub = subWeather if subWeather != 0 else weather
  resourceId = season*100 + time + sub*10
For no season, no weather, Daytime=2 this is exactly 2.
"""
import argparse
import json
from pathlib import Path

CLIENT = "JP Android 722 / 2.34.0"
SO_SHA256 = "beb7a3850ce3669b1770f9d1be6e8302aa81c5354d6bf06e6aeb59037077e271"
METHOD_RVAS = {
    "ResourcePath.GetCoursePath": "0x85869cc",
    "ResourcePath.GetCourseGrassFurPath": "0x8586c7c",
    "ResourcePath.GetCourseGatePath": "0x8586f70",
    "ResourcePath.GetCoursePath(Time)": "0x8587170",
}
COURSE_COMMON_PATH = "3d/Env/Race/race{track:05d}/race{track:05d}_0000/pfb_env_race{track:05d}_0000_{resource:03d}"
COURSE_GRASS_FUR_PATH = "3d/Env/Race/race{track:05d}/race{track:05d}_0000/pfb_env_race{track:05d}_0001_{resource:03d}"


def _validate(track_id, resource_id):
    if not isinstance(track_id, int) or not isinstance(resource_id, int):
        raise TypeError("track_id and resource_id must be int")
    if track_id < 0 or track_id > 99999:
        raise ValueError(f"track_id out of five-digit range: {track_id}")
    if resource_id < 0:
        raise ValueError(f"resource_id must be non-negative: {resource_id}")


def get_course_path(track_id, resource_id, is_divide=False):
    """ResourcePath.GetCoursePath: base course prefab, fixed segments 0,0."""
    _validate(track_id, resource_id)
    path = COURSE_COMMON_PATH.format(track=track_id, resource=resource_id)
    return path + ("_divide" if is_divide else "")


def get_course_grass_fur_path(track_id, resource_id, is_divide=False):
    """ResourcePath.GetCourseGrassFurPath: grass-fur prefab, fixed segments 0,1."""
    _validate(track_id, resource_id)
    path = COURSE_GRASS_FUR_PATH.format(track=track_id, resource=resource_id)
    return path + ("_divide" if is_divide else "")


def make_env_resource_id(season=0, weather=0, time=2, sub_weather=0):
    """CourseEnvParam.MakeID; integer enum inputs.

    season: BgSeason (None=0, Spring=1, ...)
    weather: Weather (None=0, Sunny=1, ...)
    time: Time (None=0, Morning=1, Daytime=2, Evening=3, Night=4)
    sub_weather: SubWeather (None=0, SlightlyCloudy=5); 0 falls back to weather.
    """
    for value in (season, weather, time, sub_weather):
        if not isinstance(value, int):
            raise TypeError("enum arguments must be integer values")
    sub = sub_weather if sub_weather != 0 else weather
    return season * 100 + time + sub * 10


def archive_name(path):
    """Official archive vol-json stores resource paths lower-cased."""
    return path.lower()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track-id", type=int, default=10006)
    parser.add_argument("--resource-id", type=int, default=2)
    parser.add_argument("--is-divide", action="store_true")
    args = parser.parse_args()
    print(json.dumps({
        "client": CLIENT,
        "so_sha256": SO_SHA256,
        "method_rvas": METHOD_RVAS,
        "resource_id_from_daytime": make_env_resource_id(time=2),
        "course_path": get_course_path(args.track_id, args.resource_id, args.is_divide),
        "archive_course_name": archive_name(get_course_path(args.track_id, args.resource_id, args.is_divide)),
        "grass_fur_path": get_course_grass_fur_path(args.track_id, args.resource_id, args.is_divide),
        "archive_grass_fur_name": archive_name(get_course_grass_fur_path(args.track_id, args.resource_id, args.is_divide)),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()