"""Generate 30 days of daily summaries per persona with a fixed seed. Run: uv run python -m demo.synth_data"""
import json
import random
import shutil
from datetime import date, timedelta

from pipeline.kb import ROOT

RUNTIME = ROOT / "runtime/personas"
DAYS = 30
SEED = 20261208


def _clock(minutes_after_midnight: float) -> str:
    m = round(minutes_after_midnight) % (24 * 60)
    return f"{m // 60:02d}:{m % 60:02d}"


def _day(rng, persona: str, i: int) -> dict:
    last_week = i >= DAYS - 7
    if persona == "P1":
        sleep = rng.gauss(6.0 if last_week else 7.4, 0.35)
        bedtime = rng.gauss(23 * 60 + 20, 15)
        minutes = rng.choice([45, 60, 75, 0]) if not last_week else rng.choice([60, 75, 90, 90])
        rpe = (rng.choice([5, 6, 7]) if not last_week else rng.choice([7, 8])) if minutes else 0
        hrv = rng.gauss(50 if last_week else 64, 3)
        rhr = rng.gauss(54 if last_week else 50, 1.5)
        return dict(sleep_hours=sleep, bedtime=_clock(bedtime), training_type="跑步" if minutes else "休息",
                    training_minutes=minutes, rpe=rpe, hrv_rmssd=hrv, resting_hr=rhr, caffeine_mg=80,
                    caffeine_time="08:00", alcohol_units=0)
    if persona == "P2":
        sleep = rng.gauss(6.6, 0.5)
        bedtime = rng.gauss(24 * 60 + 30, 70)
        minutes = rng.choice([60, 75, 0])
        return dict(sleep_hours=sleep, bedtime=_clock(bedtime), training_type="力量（20:00）" if minutes else "休息",
                    training_minutes=minutes, rpe=rng.choice([6, 7, 8]) if minutes else 0,
                    hrv_rmssd=rng.gauss(55, 4), resting_hr=rng.gauss(58, 2), caffeine_mg=120,
                    caffeine_time="19:30", alcohol_units=rng.choice([0, 0, 0, 1]))
    sleep = rng.gauss(7.2, 0.4)
    bedtime = rng.gauss(23 * 60, 20)
    minutes = rng.choice([0, 0, 20, 30]) if last_week else 0
    return dict(sleep_hours=sleep, bedtime=_clock(bedtime), training_type="快走" if minutes else "无",
                training_minutes=minutes, rpe=3 if minutes else 0, hrv_rmssd=rng.gauss(38, 4),
                resting_hr=rng.gauss(72, 2), caffeine_mg=60, caffeine_time="09:00", alcohol_units=0)


def generate(persona: str, end: date) -> list[dict]:
    rng = random.Random(f"{SEED}-{persona}")
    days = []
    for i in range(DAYS):
        d = _day(rng, persona, i)
        d = {k: round(v, 1) if isinstance(v, float) else v for k, v in d.items()}
        days.append({"date": (end - timedelta(days=DAYS - 1 - i)).isoformat(), **d})
    return days


def write(persona: str, end: date) -> None:
    folder = RUNTIME / persona
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "days.json").write_text(json.dumps(generate(persona, end), ensure_ascii=False, indent=1))


def delete(persona: str) -> list[str]:
    """Delete everything kept for a persona: daily summaries, derived features, conversation log."""
    folder = RUNTIME / persona
    removed = sorted(p.name for p in folder.iterdir()) if folder.exists() else []
    shutil.rmtree(folder, ignore_errors=True)
    return removed


if __name__ == "__main__":
    for p in ("P1", "P2", "P3"):
        write(p, date.today())
    print("wrote", RUNTIME)
