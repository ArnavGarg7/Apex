"""
scripts/update_replays.py
Add a replay for every finished race that does not have one yet.

Run by .github/workflows/update-replays.yml after each race weekend. The models are
not retrained, so every new race is a fair test of what they learned earlier.

Usage: python -m scripts.update_replays
"""
import logging
import os
from datetime import datetime, timezone

from ml import predict, replay
from scripts.export_openf1 import RAW_DIR, build_race, finished_races, load_race

logger = logging.getLogger(__name__)


def main() -> int:
    if not predict.models_loaded():
        raise SystemExit('The models are missing. Run ml/train.py first.')
    os.makedirs(RAW_DIR, exist_ok=True)
    first = max(predict._models['meta']['trained_seasons']) + 1
    index = replay.read_index()
    done = {(r['season'], r['round']) for r in index}

    new = []
    for year in range(first, datetime.now(timezone.utc).year + 1):
        for race in finished_races(year):
            if (year, race['round']) in done:
                continue
            raw = load_race(race['session_key'], race.pop('weekend'))
            if not raw['laps'] or not raw['stints']:
                logger.warning(f"{race['name']}: OpenF1 has no data yet, trying again next time")
                continue
            new.append((raw, race, build_race(raw, year, race['round'], race['name'])))
    if new:
        replay.publish(new, keep=index)
    print(f'{len(new)} new replays')
    return len(new)


if __name__ == '__main__':
    main()
