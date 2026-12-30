"""
backend/services/openf1_history.py

Historical data that does NOT depend on livetiming.formula1.com (which
403-blocks Cloud Run), so these features work without the home PC agent:

  * OpenF1  (2023 onwards) - calendar, telemetry, laps, stints, race control
  * Jolpica (all seasons)  - race results

All functions are synchronous - call them via run_in_executor() from routes.
They return empty results when the source has nothing, so callers can fall back.
"""
import logging
import threading
import time
from datetime import datetime, timedelta

import requests

logger = logging.getLogger(__name__)

OPENF1_BASE = 'https://api.openf1.org/v1'
JOLPICA_BASE = 'https://api.jolpi.ca/ergast/f1'
FIRST_OPENF1_YEAR = 2023

# --- HTTP with a small in-memory cache ----------------------------------------

_cache: dict = {}
_cache_lock = threading.Lock()
_CACHE_MAX = 128
_pace_lock = threading.Lock()
_last_openf1_call = 0.0
_HEADERS = {'User-Agent': 'APEX-F1-Dashboard/3.0'}


def _pace():
    """Space out OpenF1 calls: the free tier allows 3 requests per second."""
    global _last_openf1_call
    with _pace_lock:
        wait = _last_openf1_call + 0.4 - time.time()
        if wait > 0:
            time.sleep(wait)
        _last_openf1_call = time.time()


def _get_json(url: str, params: dict = None, ttl: float = 6 * 3600):
    """GET JSON, cached for `ttl` seconds. Retries briefly when rate limited."""
    key = (url, tuple(sorted((params or {}).items())))
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]

    for attempt in range(4):
        if url.startswith(OPENF1_BASE):
            _pace()
        resp = requests.get(url, params=params, timeout=20, headers=_HEADERS)
        if resp.status_code != 429:
            break
        time.sleep(1.5 * (attempt + 1))
    if resp.status_code == 404:
        return []  # OpenF1 answers 404 for "no rows match"
    resp.raise_for_status()
    data = resp.json()

    if data:
        with _cache_lock:
            if len(_cache) >= _CACHE_MAX:
                _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
            _cache[key] = (now, data)
    return data


def _openf1(endpoint: str, ttl: float = 6 * 3600, **params) -> list:
    data = _get_json(f'{OPENF1_BASE}/{endpoint}', params, ttl)
    return data if isinstance(data, list) else []


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace('Z', '+00:00'))


# --- Calendar -----------------------------------------------------------------

def get_calendar(year: int) -> list:
    """Season calendar with exact UTC race starts, in the /api/calendar shape."""
    if year < FIRST_OPENF1_YEAR:
        return []
    sessions = [s for s in _openf1('sessions', year=year, session_type='Race')
                if not s.get('is_cancelled')]
    names = {m['meeting_key']: m.get('meeting_name') for m in _openf1('meetings', year=year)}
    sprints = {s['meeting_key'] for s in sessions if s.get('session_name') == 'Sprint'}
    races = sorted((s for s in sessions if s.get('session_name') == 'Race'),
                   key=lambda s: s['date_start'])
    return [
        {
            'round_number':  i,
            'event_name':    names.get(s['meeting_key']) or f"{s.get('country_name')} Grand Prix",
            'country':       s.get('country_name'),
            'location':      s.get('location'),
            'event_format':  'sprint_qualifying' if s['meeting_key'] in sprints else 'conventional',
            'session5_date': _parse(s['date_start']).strftime('%Y-%m-%dT%H:%M:%SZ'),
        }
        for i, s in enumerate(races, 1)
    ]


# --- Race results (Jolpica) ---------------------------------------------------

def _race_result(year: int, round_num: int) -> dict:
    data = _get_json(f'{JOLPICA_BASE}/{year}/{round_num}/results.json', {'limit': 100})
    races = (data or {}).get('MRData', {}).get('RaceTable', {}).get('Races', [])
    return races[0] if races else {}


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_results(year: int, round_num: int) -> list:
    """Race classification, same shape as fastf1_service.get_session_results."""
    rows = []
    for r in _race_result(year, round_num).get('Results', []):
        driver = r.get('Driver', {})
        rows.append({
            'position':    _to_float(r.get('position')),
            'driver_code': driver.get('code') or driver.get('driverId', '???')[:3].upper(),
            'driver_name': f"{driver.get('givenName', '')} {driver.get('familyName', '')}".strip(),
            'team':        r.get('Constructor', {}).get('name', ''),
            'points':      _to_float(r.get('points')),
            'status':      r.get('status'),
            'grid_pos':    _to_float(r.get('grid')),
        })
    return rows


# --- Session lookup -----------------------------------------------------------

def _find_session(year: int, round_num: int, session_name: str) -> dict:
    """
    Find an OpenF1 session for a round. Matched on race DATE, not on list
    position, so a cancelled race can never shift us onto the wrong Grand Prix.
    """
    if year < FIRST_OPENF1_YEAR:
        return {}
    from backend.services.season_service import get_calendar as season_calendar
    event = next((e for e in season_calendar(year) if e['round_number'] == round_num), None)
    if not event or not event.get('session5_date'):
        return {}
    race_date = _parse(event['session5_date'])
    race = next(
        (s for s in _openf1('sessions', year=year, session_type='Race')
         if s.get('session_name') == 'Race' and not s.get('is_cancelled')
         and abs(_parse(s['date_start']) - race_date) < timedelta(hours=36)),
        None,
    )
    if not race:
        return {}
    if session_name == 'Race':
        return race
    return next((s for s in _openf1('sessions', meeting_key=race['meeting_key'])
                 if s.get('session_name') == session_name), {})


def _driver_numbers(session_key: int) -> dict:
    return {d.get('name_acronym'): d['driver_number']
            for d in _openf1('drivers', session_key=session_key)}


# --- Compare: qualifying telemetry --------------------------------------------

def get_telemetry_comparison(year: int, round_num: int, driver1: str, driver2: str) -> dict:
    """Fastest qualifying lap telemetry. Empty dict when OpenF1 has no data."""
    session = _find_session(year, round_num, 'Qualifying')
    if not session:
        return {}
    key = session['session_key']
    numbers = _driver_numbers(key)

    result = {}
    for code in (driver1, driver2):
        result[code] = {'telemetry': [], 'lap_time': None}
        if code not in numbers:
            continue
        laps = [l for l in _openf1('laps', session_key=key, driver_number=numbers[code])
                if l.get('lap_duration') and l.get('date_start') and not l.get('is_pit_out_lap')]
        if not laps:
            continue
        best = min(laps, key=lambda l: l['lap_duration'])
        start = _parse(best['date_start'])
        end = start + timedelta(seconds=best['lap_duration'])
        # 'date>' / 'date<' become date>=... and date<=... in the query string
        samples = _openf1('car_data', session_key=key, driver_number=numbers[code],
                          **{'date>': start.isoformat(), 'date<': end.isoformat()})
        samples.sort(key=lambda s: s['date'])

        points, distance, previous = [], 0.0, None
        for s in samples:
            at, speed = _parse(s['date']), s.get('speed') or 0
            if previous:
                seconds = (at - previous[0]).total_seconds()
                distance += (speed + previous[1]) / 2 / 3.6 * seconds
            previous = (at, speed)
            points.append({
                'distance': round(distance, 1),
                'speed':    speed,
                'throttle': min(s.get('throttle') or 0, 100),
                'brake':    bool(s.get('brake')),
                'gear':     s.get('n_gear'),
                'rpm':      s.get('rpm'),
            })
        result[code] = {'telemetry': points, 'lap_time': best['lap_duration']}

    return result if any(r['telemetry'] for r in result.values()) else {}


# --- Laps joined with tyre stints ---------------------------------------------

def _laps_with_tyres(session_key: int) -> list:
    """Every timed lap of a session with its compound, tyre age and stint."""
    stints: dict = {}
    for s in _openf1('stints', session_key=session_key):
        stints.setdefault(s['driver_number'], []).append(s)

    rows = []
    for lap in _openf1('laps', session_key=session_key):
        if not lap.get('lap_duration') or lap.get('is_pit_out_lap'):
            continue
        n = lap['lap_number']
        stint = next((s for s in stints.get(lap['driver_number'], [])
                      if (s.get('lap_start') or 0) <= n <= (s.get('lap_end') or 0)), {})
        age = (stint.get('tyre_age_at_start') or 0) + n - stint['lap_start'] + 1 if stint else 0
        rows.append({
            'number':    lap['driver_number'],
            'lap':       n,
            'time_s':    lap['lap_duration'],
            'compound':  stint.get('compound') or 'UNKNOWN',
            'tyre_life': age,
            'stint':     stint.get('stint_number') or 0,
        })
    return rows


def get_race_pace_comparison(year: int, round_num: int, driver1: str, driver2: str) -> dict:
    """Race laps for two drivers, without in/out and safety-car outliers."""
    session = _find_session(year, round_num, 'Race')
    if not session:
        return {}
    laps = _laps_with_tyres(session['session_key'])
    if not laps:
        return {}
    limit = min(l['time_s'] for l in laps) * 1.1
    numbers = _driver_numbers(session['session_key'])
    result = {
        code: [{k: l[k] for k in ('lap', 'time_s', 'compound', 'tyre_life')}
               for l in sorted(laps, key=lambda l: l['lap'])
               if l['number'] == numbers.get(code) and l['time_s'] <= limit]
        for code in (driver1, driver2)
    }
    return result if any(result.values()) else {}


def get_fp2_degradation(year: int, round_num: int) -> dict:
    """FP2 long-run tyre degradation. Empty dict when there is no data."""
    session = _find_session(year, round_num, 'Practice 2')
    if not session:
        return {}
    laps = _laps_with_tyres(session['session_key'])
    if not laps:
        return {}
    import pandas as pd
    from backend.services.fastf1_service import summarise_degradation

    codes = {num: code for code, num in _driver_numbers(session['session_key']).items()}
    limit = min(l['time_s'] for l in laps) * 1.15
    frame = pd.DataFrame([
        {'Driver': codes.get(l['number'], str(l['number'])), 'LapNumber': l['lap'],
         'LapTime_s': l['time_s'], 'Compound': l['compound'],
         'TyreLife': l['tyre_life'], 'Stint': l['stint']}
        for l in laps if l['time_s'] <= limit
    ])
    return summarise_degradation(frame, 'OpenF1')


# --- AI race story facts ------------------------------------------------------

def get_race_story_data(year: int, round_num: int) -> dict:
    """Race facts for the AI story, same shape as the FastF1 version."""
    race = _race_result(year, round_num)
    results = race.get('Results', [])
    if not results:
        return {}

    def code(r):
        return r['Driver'].get('code') or r['Driver'].get('driverId', '???')[:3].upper()

    swings, dnfs = [], []
    for r in results:
        grid, finish = int(r.get('grid') or 0), int(r.get('position') or 0)
        # positionText is a number only for classified finishers
        if not str(r.get('positionText', '')).isdigit():
            if r.get('positionText') != 'W':  # W = withdrew, never started
                dnfs.append(f"{code(r)} ({r.get('status')})")
        elif grid and abs(grid - finish) >= 5:
            verb = 'gained' if grid > finish else 'lost'
            swings.append(f"{code(r)} {verb} {abs(grid - finish)} places (P{grid}→P{finish})")

    sc_laps = []
    try:
        session = _find_session(year, round_num, 'Race')
        if session:
            sc_laps = sorted({m['lap_number'] for m in
                              _openf1('race_control', session_key=session['session_key'], category='SafetyCar')
                              if 'DEPLOYED' in (m.get('message') or '') and m.get('lap_number')})
    except Exception as e:
        logger.warning(f'Safety car lookup failed ({year} R{round_num}): {e}')

    winner = results[0]
    fastest = next((r for r in results if r.get('FastestLap', {}).get('rank') == '1'), None)
    return {
        'event_name':         race.get('raceName', f'Round {round_num}'),
        'winner':             f"{winner['Driver'].get('givenName', '')} {winner['Driver'].get('familyName', '')}".strip(),
        'winner_team':        winner.get('Constructor', {}).get('name', ''),
        'top5':               [f"P{r['position']} {code(r)}" for r in results[:5]],
        'dnfs':               dnfs,
        'fastest_lap_driver': code(fastest) if fastest else '—',
        'sc_laps':            sc_laps,
        'total_laps':         int(winner.get('laps') or 0),
        'notable_overtakes':  '; '.join(swings[:4]),
    }
