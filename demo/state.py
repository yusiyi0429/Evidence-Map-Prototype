"""Deterministic feature derivation from daily summaries. Personal data never enters the graph."""
from datetime import datetime, timezone
from statistics import mean, pstdev

SLEEP_THRESHOLD_H = 7.0  # clm-0001: adults >= 7 h per night

# Initial cut-offs (plan: windows and cut-offs may be tuned before the demo).
SLEEP_DEBT_ACTIVE_H = 3.0
HRV_ACTIVE_PCT = -10.0
LOAD_ACTIVE_PCT = 30.0
DRIFT_ACTIVE_MIN = 45.0


def _bedtime_minutes(hhmm: str) -> int:
    """Minutes after 18:00, so 23:30 and 00:30 are an hour apart, not 23."""
    h, m = map(int, hhmm.split(":"))
    return (h * 60 + m - 18 * 60) % (24 * 60)


def _load(day: dict) -> float:
    return day["training_minutes"] * day["rpe"]


def derive(days: list[dict]) -> list[dict]:
    last7, last28 = days[-7:], days[-28:]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    window7 = f"{last7[0]['date']} – {last7[-1]['date']}"

    debt = sum(max(0.0, SLEEP_THRESHOLD_H - d["sleep_hours"]) for d in last7)
    hrv_dev = (mean(d["hrv_rmssd"] for d in last7) / mean(d["hrv_rmssd"] for d in last28) - 1) * 100
    this_week = sum(_load(d) for d in last7)
    prior = [sum(_load(d) for d in days[-7 * (k + 1):-7 * k]) for k in (1, 2, 3)]
    prior_mean = mean(prior)
    # No training in the prior 3 weeks means a start, not a spike: leave the feature uncomputed.
    load_change = (this_week / prior_mean - 1) * 100 if prior_mean else None
    drift = pstdev(_bedtime_minutes(d["bedtime"]) for d in last7)

    def feature(fid, label, concept, value, unit, formula, window, active, threshold):
        return {"id": fid, "label": label, "concept": concept, "threshold": threshold,
                "value": None if value is None else round(value, 1), "unit": unit,
                "formula": formula, "window": window, "computed_at": now, "active": active}

    return [
        feature("sleep_debt", "睡眠缺口", "state/sleep-debt", debt, "h",
                f"Σ max(0, {SLEEP_THRESHOLD_H} − 睡眠时长)，近 7 天；≥ {SLEEP_DEBT_ACTIVE_H} h 视为存在",
                window7, debt >= SLEEP_DEBT_ACTIVE_H, SLEEP_DEBT_ACTIVE_H),
        feature("hrv_deviation", "HRV 偏离", "state/hrv-below-baseline", hrv_dev, "%",
                f"(近 7 天均值 ÷ 近 28 天均值 − 1) × 100；≤ {HRV_ACTIVE_PCT:g}% 视为低于基线",
                f"{last28[0]['date']} – {last28[-1]['date']}", hrv_dev <= HRV_ACTIVE_PCT, HRV_ACTIVE_PCT),
        feature("load_change", "负荷变化", "state/load-increase", load_change, "%",
                f"(本周 Σ时长×RPE ÷ 前 3 周均值 − 1) × 100；≥ {LOAD_ACTIVE_PCT:g}% 视为上升",
                f"{days[-28]['date']} – {last7[-1]['date']}", load_change is not None and load_change >= LOAD_ACTIVE_PCT,
                LOAD_ACTIVE_PCT),
        feature("schedule_drift", "作息漂移", "state/irregular-schedule", drift, "min",
                f"近 7 天入睡时间的标准差；≥ {DRIFT_ACTIVE_MIN:g} min 视为不规律", window7, drift >= DRIFT_ACTIVE_MIN, DRIFT_ACTIVE_MIN),
    ]
