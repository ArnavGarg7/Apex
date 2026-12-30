"""
scripts/export_openf1.py
Build data/processed/training_data.csv from OpenF1 (2023 onwards, free, no login).

Use this instead of fetch_history.py + export_training_data.py: since mid-October
2026 F1's own archive, which FastF1 reads, answers 401 without an F1 TV login.

Every downloaded race is kept in data/openf1/, so you can stop and re-run it.

Usage:
  python scripts/export_openf1.py --start-year 2023 --end-year 2026
"""
import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from ml.features import (RACE_CONTEXT, TYRE_CONTEXT, circuit_key, engineer_features, get_pit_loss,
                         openf1_race_history, openf1_stints, race_context, race_distance,
                         safety_car_laps, tyre_context, weekend_summary)

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

BASE = 'https://api.openf1.org/v1'
RAW_DIR = './data/openf1'
INDEX_FILE = os.path.join(RAW_DIR, 'index.json')
OUTPUT_FILE = './data/processed/training_data.csv'
SECONDS_BETWEEN_CALLS = 2.1  # the free tier allows 30 requests a minute


def get(endpoint: str, **params) -> list:
    for _ in range(6):
        time.sleep(SECONDS_BETWEEN_CALLS)
        try:
            resp = requests.get(f'{BASE}/{endpoint}', params=params, timeout=60)
        except requests.RequestException as e:
            logger.warning(f'    {endpoint}: {e}, retrying')
            continue
        if resp.status_code == 404:  # OpenF1's answer for "no rows"
            return []
        if resp.status_code == 429 or resp.status_code >= 500:
            logger.info('    OpenF1 is busy, waiting 30 s...')
            time.sleep(30)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f'{endpoint} kept failing')


def load_race(session_key: int, weekend: list) -> dict:
    """
    Raw OpenF1 data for one race, from disk if we already have it.
    weekend: every session of the same race weekend.
    """
    path = os.path.join(RAW_DIR, f'{session_key}.json')
    raw = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            raw = json.load(f)
        if 'weekend' in raw:
            return raw
    for name in ('laps', 'stints', 'drivers', 'race_control'):
        raw[name] = raw.get(name) or get(name, session_key=session_key)
    meeting = weekend[0]['meeting_key']
    raw['weekend'] = weekend_summary(
        get('stints', meeting_key=meeting), get('laps', meeting_key=meeting), session_key,
        {s['session_key'] for s in weekend if s.get('session_type') == 'Practice'},
        any(s.get('session_name') == 'Sprint' for s in weekend))
    if raw['laps'] and raw['stints']:
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(raw, f)
        os.replace(path + '.tmp', path)
    return raw


def driver_laps(laps: list, stints: list, sc_laps: set) -> pd.DataFrame:
    """One driver's OpenF1 laps in the column format engineer_features() expects."""
    stints = sorted((s for s in stints if s.get('lap_start') and s.get('lap_end')),
                    key=lambda s: s['stint_number'])
    rows = []
    for lap in sorted(laps, key=lambda l: l['lap_number']):
        n = lap['lap_number']
        i = next((i for i in reversed(range(len(stints)))
                  if stints[i]['lap_start'] <= n <= stints[i]['lap_end']), None)
        if i is None:
            continue  # tyre unknown for this lap
        stint = stints[i]
        rows.append({
            'LapNumber': n,
            'Compound': stint.get('compound') or 'UNKNOWN',
            'TyreLife': (stint.get('tyre_age_at_start') or 0) + n - stint['lap_start'] + 1,
            'LapTime': pd.to_timedelta(lap.get('lap_duration'), unit='s'),
            'TrackStatus': '4' if n in sc_laps else '1',
            'Stint': i + 1,
            # The last lap of every stint but the final one ends in the pits
            'PitInTime': pd.Timedelta(0) if i + 1 < len(stints) and n == stint['lap_end'] else pd.NaT,
        })
    return pd.DataFrame(rows)


def build_race(raw: dict, season: int, round_num: int, event_name: str) -> pd.DataFrame:
    circuit_id = circuit_key(event_name, season)
    total_laps = race_distance(raw['laps'])
    raw = {**raw, 'laps': [l for l in raw['laps'] if l['lap_number'] <= total_laps]}
    sc_laps = safety_car_laps(raw['race_control'], total_laps)
    ends, stops = openf1_race_history(raw['laps'], raw['stints'])
    runs = openf1_stints(raw['stints'])
    codes = {d['driver_number']: d.get('name_acronym') for d in raw['drivers']}

    frames = []
    for number in sorted({l['driver_number'] for l in raw['laps']}):
        laps = driver_laps([l for l in raw['laps'] if l['driver_number'] == number],
                           [s for s in raw['stints'] if s['driver_number'] == number], sc_laps)
        if len(laps) < 5:
            continue
        rows = engineer_features(laps, circuit_id, total_laps, get_pit_loss(circuit_id))
        context = [race_context(ends, stops, number, lap) for lap in rows['lap_number']]
        rows[RACE_CONTEXT] = pd.DataFrame(context, index=rows.index, columns=RACE_CONTEXT).astype(float)
        tyres = [tyre_context(ends, runs, raw.get('weekend'), number, lap, total_laps) for lap in rows['lap_number']]
        rows[TYRE_CONTEXT] = pd.DataFrame(tyres, index=rows.index, columns=TYRE_CONTEXT).astype(float)
        # Identifiers, for splitting by race. ml/train.py never trains on them.
        rows.insert(0, 'season', season)
        rows.insert(1, 'round', round_num)
        rows.insert(2, 'race', f'{season}_{round_num:02d}_{circuit_id}')
        rows.insert(3, 'driver', codes.get(number) or str(number))
        rows.insert(4, 'driver_number', number)
        frames.append(rows)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def finished_races(year: int) -> list:
    """[{session_key, season, round, name, date, weekend}] for races that are over."""
    finished_before = datetime.now(timezone.utc) - timedelta(hours=6)
    names = {m['meeting_key']: m['meeting_name'] for m in get('meetings', year=year)}
    sessions = get('sessions', year=year)
    races = sorted((s for s in sessions if s['session_name'] == 'Race' and not s.get('is_cancelled')),
                   key=lambda s: s['date_start'])
    return [
        {'session_key': race['session_key'], 'season': year, 'round': round_num,
         'name': names.get(race['meeting_key'], 'unknown'), 'date': race['date_start'][:10],
         'weekend': [s for s in sessions if s['meeting_key'] == race['meeting_key']]}
        for round_num, race in enumerate(races, 1)
        if datetime.fromisoformat(race['date_start'].replace('Z', '+00:00')) < finished_before
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--start-year', type=int, default=2023)
    parser.add_argument('--end-year', type=int, default=2026)
    args = parser.parse_args()
    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)

    frames, skipped, index = [], [], []
    for year in range(args.start_year, args.end_year + 1):
        races = finished_races(year)
        logger.info(f'Season {year}: {len(races)} races')
        for race in races:
            label = f"[{year} R{race['round']}] {race['name']}"
            try:
                raw = load_race(race['session_key'], race.pop('weekend'))
                rows = build_race(raw, year, race['round'], race['name']) if raw['laps'] and raw['stints'] else pd.DataFrame()
            except Exception as e:
                logger.warning(f'  {label}: FAILED - {e}')
                rows = pd.DataFrame()
            if rows.empty:
                skipped.append(label)
                continue
            frames.append(rows)
            index.append({**race, 'race': rows['race'].iloc[0]})
            logger.info(f"  {label}: {len(rows)} laps, {rows['pitted_next_lap'].sum()} stops")

    if not frames:
        raise SystemExit('No races downloaded. Check your internet connection and try again.')
    with open(INDEX_FILE, 'w', encoding='utf-8') as f:  # used by scripts/build_replays.py
        json.dump(index, f, indent=1, ensure_ascii=False)
    data = pd.concat(frames, ignore_index=True)
    data.to_csv(OUTPUT_FILE, index=False)
    logger.info(f"Exported {len(data)} laps from {data['race'].nunique()} races to {OUTPUT_FILE}")
    if skipped:
        logger.warning(f'No data for {len(skipped)} races: {", ".join(skipped)}. Re-run to try them again.')


if __name__ == '__main__':
    main()
