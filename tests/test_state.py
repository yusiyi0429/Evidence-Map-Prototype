"""Golden test: features from a hand-built 28-day sequence equal hand-computed values."""
from datetime import date, timedelta

from demo.state import derive


def make_days():
    days = []
    for i in range(28):
        last_week = i >= 21
        days.append({
            "date": (date(2026, 11, 11) + timedelta(days=i)).isoformat(),
            "sleep_hours": 6.0 if last_week else 8.0,       # 7 nights x 1 h short = 7 h debt
            "bedtime": ("23:00" if i % 2 else "00:00") if last_week else "23:00",
            "hrv_rmssd": 40.0 if last_week else 60.0,
            "training_minutes": 60, "rpe": 8 if last_week else 4,
        })
    return days


def test_features_match_hand_calculation():
    f = {x["id"]: x for x in derive(make_days())}
    assert f["sleep_debt"]["value"] == 7.0 and f["sleep_debt"]["active"]
    # 7-day mean 40, 28-day mean (21*60 + 7*40)/28 = 55 -> 40/55 - 1 = -27.3 %
    assert f["hrv_deviation"]["value"] == -27.3 and f["hrv_deviation"]["active"]
    # this week 7*60*8 = 3360, prior weeks 7*60*4 = 1680 each -> +100 %
    assert f["load_change"]["value"] == 100.0 and f["load_change"]["active"]
    # bedtimes 23:00 x4 (odd days) and 00:00 x3 -> population sd of {300 x4, 360 x3} = sqrt(6171.4 / 7) = 29.7 min
    assert f["schedule_drift"]["value"] == 29.7 and not f["schedule_drift"]["active"]


def test_load_change_is_not_computed_without_prior_training():
    days = make_days()
    for d in days[:21]:
        d["training_minutes"] = 0
    f = {x["id"]: x for x in derive(days)}
    assert f["load_change"]["value"] is None and not f["load_change"]["active"]
