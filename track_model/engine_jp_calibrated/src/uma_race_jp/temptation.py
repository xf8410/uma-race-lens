"""焦躁。对照 GlobalSim rushing。判定时刻表驱动：
开始后每 TemptationEndCheckTime 秒恰好判定一次（PR#1 修复口径，
不用取模浮点比较，避免第一帧误判结束）。"""
import math

from .constants import (PERCENT, STYLE_NIGE, STYLE_OIKOMI,
                        STYLE_SASHI, STYLE_SENKO,
                        TEMPTATION_VAL_DIVISOR, WISDOM_LOG_COEF)


def draw_section(params, horse, rng):
    """开赛抽焦躁赛段；不中返回 -1。概率公式 [社区]。"""
    wiz = horse.stat("wisdom")
    start_per = ((params.num("Temptation.TemptationStartPerVal1")
                  / TEMPTATION_VAL_DIVISOR)
                 / math.log10(wiz * WISDOM_LOG_COEF + 1.0)) \
        * ((params.num("Temptation.TemptationStartPerVal1")
            / TEMPTATION_VAL_DIVISOR)
           / math.log10(wiz * WISDOM_LOG_COEF + 1.0)) \
        + horse.temptation_rate_add
    if rng.random(horse.index, "temptation_lot", 0) * PERCENT >= start_per:
        return -1
    lo = int(params.num("Temptation.TemptationLotSectionMin"))
    hi = int(params.num("Temptation.TemptationLotSectionMax"))
    span = hi - lo + 1
    return lo + int(rng.random(horse.index, "temptation_section", 0) * span) % span


def _temptation_style(params, horse, rng):
    roll = rng.random(horse.index, "temptation_style", 0) * PERCENT
    t = "Temptation."
    style = horse.spec.style
    if style <= STYLE_SENKO:
        return STYLE_NIGE
    if style == STYLE_SASHI:
        return STYLE_NIGE if roll < params.num(t + "SashiToNigePer") \
            else STYLE_SENKO
    if roll < params.num(t + "OikomiToNigePer"):
        return STYLE_NIGE
    if roll < params.num(t + "OikomiToNigePer") + params.num(t + "OikomiToSenkoPer"):
        return STYLE_SENKO
    return STYLE_SASHI


def update(params, horse, section, time_s, rng, tick, events):
    if (section == horse.temptation_section and not horse.temptation
            and horse.temptation_deadline_s == 0.0):
        horse.temptation = True
        horse.temptation_count += 1
        horse.temptation_style = _temptation_style(params, horse, rng)
        horse.temptation_next_check_s = time_s + params.num(
            "Temptation.TemptationEndCheckTime")
        horse.temptation_deadline_s = time_s + params.num(
            "Temptation.TemptationForceEndTime")
        events.append({"type": "temptation_start", "horse": horse.spec.name,
                       "time_s": time_s, "pos_m": horse.pos_m})
    if not horse.temptation:
        return
    ended = time_s >= horse.temptation_deadline_s
    if not ended and time_s >= horse.temptation_next_check_s:
        horse.temptation_next_check_s += params.num(
            "Temptation.TemptationEndCheckTime")
        ended = rng.random(horse.index, "temptation_end", tick) * PERCENT \
            < params.num("Temptation.TemptationEndPer")
    if ended:
        horse.temptation = False
        events.append({"type": "temptation_end", "horse": horse.spec.name,
                       "time_s": time_s, "pos_m": horse.pos_m})
