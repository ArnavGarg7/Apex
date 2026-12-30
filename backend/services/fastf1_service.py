"""
backend/services/fastf1_service.py
FastF1 historical data service — complete, with telemetry comparison, 
all-time drivers/constructors, topology for all 24 circuits.
All functions are synchronous — call via asyncio.run_in_executor() from routes.
"""
import logging
import fastf1
import pandas as pd
import numpy as np
from pathlib import Path

logger = logging.getLogger(__name__)

# Cache directory - Use /tmp for Cloud Run compatibility
import os
cache_dir = Path(os.environ.get('FASTF1_CACHE_DIR', '/tmp/ff1_cache'))
cache_dir.mkdir(parents=True, exist_ok=True)
fastf1.Cache.enable_cache(str(cache_dir))


def _safe_val(val):
    """Convert numpy/pandas NaN to None for JSON serialization."""
    try:
        if pd.isna(val):
            return None
    except Exception:
        pass
    return val


# ─── Laps ────────────────────────────────────────────────────────────────────

def get_race_laps(year: int, round: int, driver: str = None) -> list:
    try:
        session = fastf1.get_session(year, round, 'R')
        session.load(laps=True, telemetry=False, weather=False, messages=False)
        laps = session.laps
        if driver:
            laps = laps[laps['Driver'] == driver]
        return [
            {
                'driver':       row['Driver'],
                'lap_number':   _safe_val(row['LapNumber']),
                'lap_time_s':   row['LapTime'].total_seconds() if pd.notna(row['LapTime']) else None,
                'compound':     _safe_val(row['Compound']),
                'tyre_life':    _safe_val(row['TyreLife']),
                'pit_out_lap':  bool(row['PitOutLap']),
                'pit_in_lap':   bool(row['PitInLap']),
            }
            for _, row in laps.iterrows()
        ]
    except Exception as e:
        logger.error(f"FastF1 laps error ({year} R{round}): {e}")
        return []


# ─── Session Results ──────────────────────────────────────────────────────────

def get_session_results(year: int, round: int) -> list:
    try:
        session = fastf1.get_session(year, round, 'R')
        session.load(laps=False, telemetry=False, weather=False)
        results = session.results
        return [
            {
                'position':     _safe_val(row['Position']),
                'driver_code':  row['Abbreviation'],
                'driver_name':  row['FullName'],
                'team':         row['TeamName'],
                'points':       _safe_val(row['Points']),
                'status':       row['Status'],
                'grid_pos':     _safe_val(row['GridPosition']),
            }
            for _, row in results.iterrows()
        ]
    except Exception as e:
        logger.error(f"FastF1 results error ({year} R{round}): {e}")
        return []


# ─── Standings ───────────────────────────────────────────────────────────────

_STANDINGS_CACHE = {}      # (year, after_round) -> (fetched_at, standings)
_STANDINGS_TTL = 30 * 60   # so a running season picks up new results

def get_standings(year: int, after_round: int = None) -> dict:
    """
    Driver & Constructor standings from Ergast mirror (Jolpica).
    Latest standings by default, or as they stood after `after_round`.
    """
    import time
    cache_key = (year, after_round)
    cached = _STANDINGS_CACHE.get(cache_key)
    if cached and time.time() - cached[0] < _STANDINGS_TTL:
        return cached[1]

    try:
        import requests
        scope = f"{year}/{after_round}" if after_round else str(year)
        drivers_url = f"https://api.jolpi.ca/ergast/f1/{scope}/driverStandings.json"
        cons_url = f"https://api.jolpi.ca/ergast/f1/{scope}/constructorStandings.json"

        d_res = requests.get(drivers_url, timeout=10).json()
        c_res = requests.get(cons_url, timeout=10).json()

        d_standings = d_res.get('MRData', {}).get('StandingsTable', {}).get('StandingsLists', [])
        c_standings = c_res.get('MRData', {}).get('StandingsTable', {}).get('StandingsLists', [])

        drivers = []
        if d_standings and d_standings[0].get('DriverStandings'):
            drv_list = d_standings[0]['DriverStandings']
            leader_pts = float(drv_list[0].get('points', 0))
            for row in drv_list:
                pts = float(row.get('points', 0))
                driver = row.get('Driver', {})
                teams = row.get('Constructors', [])
                team_name = teams[0].get('name', '') if teams else ''
                drivers.append({
                    'position':       int(row.get('position', 0)),
                    'driver_code':    driver.get('code') or driver.get('driverId'),
                    'driver_name':    f"{driver.get('givenName','')} {driver.get('familyName','')}".strip(),
                    'team_name':      team_name,
                    'points':         pts,
                    'wins':           int(row.get('wins', 0)),
                    'gap_to_leader':  0 if int(row.get('position', 0)) == 1 else leader_pts - pts,
                })

        constructors = []
        if c_standings and c_standings[0].get('ConstructorStandings'):
            con_list = c_standings[0]['ConstructorStandings']
            leader_pts = float(con_list[0].get('points', 0))
            for row in con_list:
                pts = float(row.get('points', 0))
                team = row.get('Constructor', {})
                constructors.append({
                    'position':      int(row.get('position', 0)),
                    'team_name':     team.get('name', ''),
                    'points':        pts,
                    'wins':          int(row.get('wins', 0)),
                    'gap_to_leader': 0 if int(row.get('position', 0)) == 1 else leader_pts - pts,
                })

        result = {'drivers': drivers, 'constructors': constructors}
        if drivers:
            _STANDINGS_CACHE[cache_key] = (time.time(), result)
        return result

    except Exception as e:
        logger.error(f"Standings API error ({year}): {e}")
        return {'drivers': [], 'constructors': []}


# ─── Calendar ─────────────────────────────────────────────────────────────────

def get_calendar(year: int) -> list:
    try:
        schedule = fastf1.get_event_schedule(year)
        events = []
        for _, row in schedule.iterrows():
            round_num = _safe_val(row.get('RoundNumber'))
            if not round_num or round_num == 0:
                continue  # Skip pre-season testing entries
            # Emit explicit UTC ("Z"); without it browsers read the time as local
            race_start = row.get('Session5DateUtc')
            if pd.isna(race_start):
                race_start = row.get('EventDate')
            events.append({
                'round_number':  int(round_num),
                'event_name':    row.get('EventName'),
                'country':       row.get('Country'),
                'location':      row.get('Location'),
                'event_format':  row.get('EventFormat'),
                'session5_date': pd.Timestamp(race_start).strftime('%Y-%m-%dT%H:%M:%SZ') if pd.notna(race_start) else None,
            })
        return events
    except Exception as e:
        logger.error(f"FastF1 calendar error ({year}): {e}")
        return []


def get_current_event_info(year: int) -> dict:
    """Find the event currently in progress or most recently started based on session dates.
    Used as a fallback when OpenF1 restricts access during a live race."""
    import datetime as dt
    try:
        schedule = fastf1.get_event_schedule(year, include_testing=False)
        now = dt.datetime.now(dt.timezone.utc)

        for _, event in schedule.iterrows():
            round_num = event.get('RoundNumber', 0)
            if not round_num or round_num == 0:
                continue
            # Session5 = Race, Session4 = Sprint or Quali
            for session_col in ['Session5DateUtc', 'Session4DateUtc', 'Session3DateUtc']:
                session_date = event.get(session_col)
                if session_date is None:
                    continue
                try:
                    import pandas as pd
                    if pd.isna(session_date):
                        continue
                    session_start = pd.Timestamp(session_date).tz_localize('UTC') if pd.Timestamp(session_date).tzinfo is None else pd.Timestamp(session_date).tz_convert('UTC')
                    session_end_est = session_start + dt.timedelta(hours=3)
                    if session_start <= pd.Timestamp(now) <= session_end_est:
                        session_name = 'Race' if session_col == 'Session5DateUtc' else ('Sprint' if session_col == 'Session4DateUtc' else 'Qualifying')
                        return {
                            'meeting_name':       str(event.get('EventName', '')),
                            'country_name':       str(event.get('Country', '')),
                            'circuit_short_name': str(event.get('Location', '')),
                            'session_name':       session_name,
                            'round_number':       int(round_num),
                            'is_running':         True,
                        }
                except Exception:
                    continue

        # No session currently running — return the most recently started event
        latest = schedule.iloc[-1]
        return {
            'meeting_name':       str(latest.get('EventName', '')),
            'country_name':       str(latest.get('Country', '')),
            'circuit_short_name': str(latest.get('Location', '')),
            'session_name':       'Race',
            'round_number':       int(latest.get('RoundNumber', 0)),
        }
    except Exception as e:
        logger.error(f"get_current_event_info error: {e}")
        return {}



# ─── Circuit History ──────────────────────────────────────────────────────────

# Map from circuit_id → partial event name for search
CIRCUIT_GP_MAP = {
    'bahrain':      'Bahrain',
    'saudi_arabia': 'Saudi',
    'australia':    'Australian',
    'japan':        'Japanese',
    'china':        'Chinese',
    'miami':        'Miami',
    'imola':        'Emilia',
    'monaco':       'Monaco',
    'canada':       'Canadian',
    'spain':        'Spanish',
    'austria':      'Austrian',
    'silverstone':  'British',
    'hungary':      'Hungarian',
    'spa':          'Belgian',
    'zandvoort':    'Dutch',
    'monza':        'Italian',
    'baku':         'Azerbaijan',
    'singapore':    'Singapore',
    'austin':       'United States',
    'mexico':       'Mexico',
    'brazil':       'São Paulo',
    'vegas':        'Las Vegas',
    'qatar':        'Qatar',
    'abu_dhabi':    'Abu Dhabi',
}


def get_circuit_history(circuit_id: str) -> list:
    """Get race winners from last 6 years at a circuit."""
    gp_name = CIRCUIT_GP_MAP.get(circuit_id.lower(), circuit_id)
    import datetime
    current_year = datetime.date.today().year
    results = []
    for year in range(current_year - 1, current_year - 8, -1):
        try:
            schedule = fastf1.get_event_schedule(year)
            # Try broad match across EventName, Country, and Location, excluding testing (Round 0)
            event = schedule[
                (schedule['RoundNumber'] > 0) & (
                    schedule['EventName'].str.contains(gp_name, case=False, na=False) |
                    schedule['Country'].str.contains(gp_name, case=False, na=False) |
                    schedule['Location'].str.contains(gp_name, case=False, na=False)
                )
            ]
            if event.empty:
                continue
            round_num = int(event.iloc[0]['RoundNumber'])
            # Skip pre-season testing
            if round_num == 0:
                continue
            session = fastf1.get_session(year, round_num, 'R')
            session.load(laps=False, telemetry=False, weather=False)
            if session.results.empty:
                continue
            winner = session.results.iloc[0]
            results.append({
                'year':   year,
                'winner': str(winner.get('FullName', 'Unknown')),
                'team':   str(winner.get('TeamName', 'Unknown')),
            })
        except Exception:
            continue
    return results



# ─── Circuit Topology (for 2D SVG rendering) ─────────────────────────────────

def get_circuit_topology(year: int, round_num: int) -> list:
    """Load fastest qualifying lap telemetry to extract X, Y track trace."""
    try:
        session = fastf1.get_session(year, round_num, 'Q')
        session.load(laps=True, telemetry=True, weather=False, messages=False)
        fastest_lap = session.laps.pick_fastest()
        if fastest_lap is None or pd.isna(fastest_lap['LapTime']):
            return []
        telemetry = fastest_lap.get_telemetry()
        # 1 in 8 points gives a smooth yet lightweight SVG
        sampled = telemetry.iloc[::8]
        points = [
            {'x': _safe_val(row['X']), 'y': _safe_val(row['Y'])}
            for _, row in sampled.iterrows()
            if not pd.isna(row['X']) and not pd.isna(row['Y'])
        ]
        return points
    except Exception as e:
        logger.error(f"FastF1 topology error ({year} R{round_num}): {e}")
        return []


def get_circuit_topology_by_id(circuit_id: str) -> list:
    """Find the most recent year the circuit was run and fetch its topology."""
    import datetime
    current_year = datetime.date.today().year
    gp_name = CIRCUIT_GP_MAP.get(circuit_id.lower(), circuit_id)

    for year in range(current_year - 1, current_year - 7, -1):
        try:
            schedule = fastf1.get_event_schedule(year)
            event = schedule[
                (schedule['RoundNumber'] > 0) & (
                    schedule['EventName'].str.contains(gp_name, case=False, na=False) |
                    schedule['Country'].str.contains(gp_name, case=False, na=False) |
                    schedule['Location'].str.contains(gp_name, case=False, na=False)
                )
            ]
            if not event.empty:
                round_num = int(event.iloc[0]['RoundNumber'])
                data = get_circuit_topology(year, round_num)
                if data:
                    return data
        except Exception:
            continue
    return []


# ─── Telemetry Comparison (H2H) ───────────────────────────────────────────────

def get_telemetry_comparison(year: int, round_num: int, driver1: str, driver2: str) -> dict:
    """Fetch fastest qualifying lap telemetry for two drivers and return downsampled trace."""
    try:
        session = fastf1.get_session(year, round_num, 'Q')
        session.load(laps=True, telemetry=True, weather=False, messages=False)

        result = {}
        for code in [driver1, driver2]:
            try:
                laps = session.laps.pick_drivers(code)
                if laps.empty:
                    result[code] = {'telemetry': [], 'lap_time': None}
                    continue
                fastest = laps.pick_fastest()
                if fastest is None or pd.isna(fastest['LapTime']):
                    result[code] = {'telemetry': [], 'lap_time': None}
                    continue
                tel = fastest.get_telemetry().add_distance()
                # Downsample to ~200 points max
                step = max(1, len(tel) // 200)
                sampled = tel.iloc[::step]
                points = []
                for _, row in sampled.iterrows():
                    points.append({
                        'distance': _safe_val(row.get('Distance')),
                        'speed':    _safe_val(row.get('Speed')),
                        'throttle': _safe_val(row.get('Throttle')),
                        'brake':    bool(row.get('Brake', False)),
                        'gear':     _safe_val(row.get('nGear')),
                        'rpm':      _safe_val(row.get('RPM')),
                    })
                lt = fastest['LapTime'].total_seconds() if pd.notna(fastest['LapTime']) else None
                result[code] = {'telemetry': points, 'lap_time': lt}
            except Exception as inner:
                logger.error(f"Telemetry for {code}: {inner}")
                result[code] = {'telemetry': [], 'lap_time': None}

        return result

    except Exception as e:
        logger.error(f"FastF1 compare error ({year} R{round_num}, {driver1} vs {driver2}): {e}")
        return {driver1: {'telemetry': [], 'lap_time': None}, driver2: {'telemetry': [], 'lap_time': None}}


# ─── Race Pace Comparison ────────────────────────────────────────────────────

def get_race_pace_comparison(year: int, round_num: int, driver1: str, driver2: str) -> dict:
    """Fetch all race laps for two drivers to plot race pace and tyre degradation."""
    try:
        session = fastf1.get_session(year, round_num, 'R')
        session.load(laps=True, telemetry=False, weather=False, messages=False)
        result = {}
        for code in [driver1, driver2]:
            try:
                laps = session.laps.pick_drivers(code)
                if laps.empty:
                    result[code] = []
                    continue
                
                # Filter out obvious anomalies (in/out laps, super slow laps under SC)
                quick_laps = laps.pick_quicklaps(threshold=1.1)
                
                points = []
                for _, row in quick_laps.iterrows():
                    points.append({
                        'lap': int(row['LapNumber']),
                        'time_s': row['LapTime'].total_seconds(),
                        'compound': str(row['Compound']),
                        'tyre_life': int(row['TyreLife']) if pd.notna(row['TyreLife']) else 0,
                    })
                result[code] = points
            except Exception:
                result[code] = []
                
        return result
    except Exception as e:
        logger.error(f"Race pace error ({year} R{round_num}): {e}")
        return {driver1: [], driver2: []}


# ─── All-time Driver & Constructor Databases ──────────────────────────────────

def get_all_drivers() -> list:
    """Fetch all-time F1 drivers via Ergast with pagination."""
    try:
        import requests
        all_drivers = []
        limit = 100
        offset = 0
        total = 999  # Placeholder, will be updated from response

        while offset < total:
            url = f'https://api.jolpi.ca/ergast/f1/drivers.json?limit={limit}&offset={offset}'
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            data = r.json().get('MRData', {})
            
            drivers = data.get('DriverTable', {}).get('Drivers', [])
            if not drivers:
                break
                
            total = int(data.get('total', 0))
            
            for d in drivers:
                all_drivers.append({
                    'driver_id':  d.get('driverId', ''),
                    'code':       d.get('code', ''),
                    'full_name':  f"{d.get('givenName','')} {d.get('familyName','')}".strip(),
                    'nationality':d.get('nationality', ''),
                    'dob':        d.get('dateOfBirth', ''),
                })
            
            offset += limit
            if offset >= total:
                break
                
        return all_drivers
    except Exception as e:
        logger.error(f"Ergast drivers error: {e}")
        return []


def get_all_constructors() -> list:
    """Fetch all-time F1 constructors via Ergast with pagination."""
    try:
        import requests
        all_constructors = []
        limit = 100
        offset = 0
        total = 999

        while offset < total:
            url = f'https://api.jolpi.ca/ergast/f1/constructors.json?limit={limit}&offset={offset}'
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            data = r.json().get('MRData', {})
            
            constructors = data.get('ConstructorTable', {}).get('Constructors', [])
            if not constructors:
                break
                
            total = int(data.get('total', 0))
            
            for c in constructors:
                all_constructors.append({
                    'constructor_id': c.get('constructorId', ''),
                    'name':           c.get('name', ''),
                    'nationality':    c.get('nationality', ''),
                })
            
            offset += limit
            if offset >= total:
                break

        return all_constructors
    except Exception as e:
        logger.error(f"Ergast constructors error: {e}")
        return []


# ─── Teammate Battle ──────────────────────────────────────────────────────────

def get_teammate_battle(year: int) -> list:
    """
    For each constructor that season, returns head-to-head statistics between
    the two main drivers: qualifying gap average, qualifying wins, race wins,
    points totals. Uses Ergast for the season roster + FastF1 for session outcomes.
    """
    import requests

    def _fetch_all_ergast(base_url):
        results = []
        offset = 0
        limit = 100
        while True:
            url = f"{base_url}?limit={limit}&offset={offset}"
            try:
                resp = requests.get(url, timeout=10).json()
                mrdata = resp.get('MRData', {})
                races = mrdata.get('RaceTable', {}).get('Races', [])
                results.extend(races)
                total = int(mrdata.get('total', 0))
                offset += limit
                if offset >= total or not races:
                    break
            except Exception as e:
                logger.error(f"Ergast pagination error at {url}: {e}")
                break
        return results

    try:
        # 1. Fetch all race results round-by-round from Ergast Jolpica mirror
        race_list = _fetch_all_ergast(f"https://api.jolpi.ca/ergast/f1/{year}/results.json")
    except Exception as e:
        logger.error(f"Ergast race results error ({year}): {e}")
        return []

    # Build per-team lists of drivers and their race finish positions
    team_data: dict = {}  # team_name -> {driver_code: {wins, points, rounds}}

    for race in race_list:
        results = race.get('Results', [])
        for r in results:
            constructor = r.get('Constructor', {}).get('name', 'Unknown')
            driver = r.get('Driver', {})
            code = driver.get('code') or driver.get('driverId', '???')
            name = f"{driver.get('givenName','')} {driver.get('familyName','')}".strip()
            try:
                pts = float(r.get('points', 0))
                grid = int(r.get('grid', 0))
                pos = int(r.get('position', 99))
                status = r.get('status', '')
                won = (pos == 1 and 'Finished' in status or pos == 1)
            except Exception:
                pts, grid, pos, won = 0, 0, 99, False

            if constructor not in team_data:
                team_data[constructor] = {}
            if code not in team_data[constructor]:
                team_data[constructor][code] = {
                    'name': name, 'code': code, 'wins': 0, 'points': 0.0, 'rounds': 0
                }
            team_data[constructor][code]['points'] += pts
            team_data[constructor][code]['wins'] += (1 if won else 0)
            team_data[constructor][code]['rounds'] += 1

    # 2. Fetch qualifying results for gap analysis
    try:
        qual_rounds = _fetch_all_ergast(f"https://api.jolpi.ca/ergast/f1/{year}/qualifying.json")
    except Exception as e:
        logger.warning(f"Ergast qualifying error ({year}): {e}")
        qual_rounds = []

    # Build team->driver->Q3/Q2/Q1 times per round for gap calculation
    qual_team: dict = {}  # team -> {round_num: {code: best_time_s}}

    for race in qual_rounds:
        rnd = race.get('round', '0')
        for qr in race.get('QualifyingResults', []):
            constructor = qr.get('Constructor', {}).get('name', 'Unknown')
            driver = qr.get('Driver', {})
            code = driver.get('code') or driver.get('driverId', '???')
            # Pick best time across Q3/Q2/Q1
            best_s = None
            for key in ('Q3', 'Q2', 'Q1'):
                t = qr.get(key, '')
                if t and ':' in t:
                    try:
                        parts = t.split(':')
                        s = float(parts[0]) * 60 + float(parts[1])
                        if best_s is None or s < best_s:
                            best_s = s
                    except Exception:
                        pass
            if best_s is not None:
                if constructor not in qual_team:
                    qual_team[constructor] = {}
                if rnd not in qual_team[constructor]:
                    qual_team[constructor][rnd] = {}
                qual_team[constructor][rnd][code] = best_s

    # 3. Assemble final output — one entry per constructor with exactly 2 drivers
    output = []
    for team, drivers in team_data.items():
        driver_list = sorted(drivers.values(), key=lambda d: d['points'], reverse=True)
        if len(driver_list) < 2:
            continue  # Skip teams where we can't form a true H2H pair
        d1, d2 = driver_list[0], driver_list[1]

        # Qualifying gap analysis
        gaps = []
        quali_wins_d1 = 0
        quali_wins_d2 = 0
        team_rounds = qual_team.get(team, {})
        for rnd, times in team_rounds.items():
            t1 = times.get(d1['code'])
            t2 = times.get(d2['code'])
            if t1 and t2:
                gap = round(t1 - t2, 3)  # positive means d1 slower
                gaps.append(gap)
                if t1 < t2:
                    quali_wins_d1 += 1
                else:
                    quali_wins_d2 += 1

        avg_gap = round(sum(gaps) / len(gaps), 3) if gaps else 0.0

        output.append({
            'team': team,
            'driver1': {
                'code':   d1['code'],
                'name':   d1['name'],
                'wins':   d1['wins'],
                'points': d1['points'],
                'quali_wins': quali_wins_d1,
            },
            'driver2': {
                'code':   d2['code'],
                'name':   d2['name'],
                'wins':   d2['wins'],
                'points': d2['points'],
                'quali_wins': quali_wins_d2,
            },
            'avg_quali_gap_s': avg_gap,  # negative = d1 faster
            'rounds_compared': len(gaps),
        })

    # Sort by combined team points
    output.sort(key=lambda t: t['driver1']['points'] + t['driver2']['points'], reverse=True)
    return output


# ─── Race Story Data ───────────────────────────────────────────────────────────

def get_race_story_data(year: int, round_num: int) -> dict:
    """
    Extract structured race narrative facts for a given round:
    winner, top-5, fastest lap, SC laps, DNFs, notable position swings.
    """
    try:
        session = fastf1.get_session(year, round_num, 'R')
        session.load(laps=True, telemetry=False, weather=False, messages=True)

        if session.results.empty:
            return {}

        results = session.results
        winner_row = results.iloc[0]
        event_name = session.event.get('EventName', f'Round {round_num}')
        total_laps = int(session.laps['LapNumber'].max()) if not session.laps.empty else 0

        # Top 5
        top5 = []
        for _, row in results.head(5).iterrows():
            pos = _safe_val(row.get('Position'))
            code = row.get('Abbreviation', '???')
            if pos is not None:
                top5.append(f"P{int(pos)} {code}")

        # DNFs
        dnf_statuses = ['Retired', 'Accident', 'Collision', 'Engine', 'Gearbox',
                        'Hydraulics', 'Mechanical', 'Power Unit', 'Suspension']
        dnfs = []
        for _, row in results.iterrows():
            status = str(row.get('Status', ''))
            if any(s.lower() in status.lower() for s in dnf_statuses):
                dnfs.append(f"{row.get('Abbreviation','?')} ({status})")

        # Fastest lap driver
        fastest_lap_driver = '—'
        try:
            fl = session.laps.pick_fastest()
            if fl is not None and not fl.empty:
                fastest_lap_driver = fl.get('Driver', '—')
        except Exception:
            pass

        # Safety car laps — look for 'SafetyCar' in track status messages
        sc_laps = []
        try:
            if hasattr(session, 'track_status') and session.track_status is not None:
                sc_rows = session.track_status[session.track_status['Status'].isin(['4', '5', '6'])]
                sc_laps = sorted(set(
                    int(session.laps.loc[session.laps['Time'] >= row['Time'], 'LapNumber'].iloc[0])
                    for _, row in sc_rows.iterrows()
                    if not session.laps.loc[session.laps['Time'] >= row['Time']].empty
                ))
        except Exception:
            sc_laps = []

        # Notable position changes (grid vs finish)
        position_swings = []
        for _, row in results.iterrows():
            grid = _safe_val(row.get('GridPosition'))
            finish = _safe_val(row.get('Position'))
            code = row.get('Abbreviation', '?')
            if grid and finish:
                try:
                    swing = int(grid) - int(finish)
                    if swing >= 5:
                        position_swings.append(f"{code} gained {swing} places (P{int(grid)}→P{int(finish)})")
                    elif swing <= -5:
                        position_swings.append(f"{code} lost {abs(swing)} places (P{int(grid)}→P{int(finish)})")
                except Exception:
                    pass

        return {
            'event_name':          event_name,
            'winner':              str(winner_row.get('FullName', '?')),
            'winner_team':         str(winner_row.get('TeamName', '?')),
            'top5':                top5,
            'dnfs':                dnfs,
            'fastest_lap_driver':  fastest_lap_driver,
            'sc_laps':             sc_laps,
            'total_laps':          total_laps,
            'notable_overtakes':   '; '.join(position_swings[:4]) if position_swings else '',
        }

    except Exception as e:
        logger.error(f"Race story data error ({year} R{round_num}): {e}")
        return {}


def get_circuit_heatmap(circuit_id: str, year: int = 2024) -> list:
    """Fetch telemetry points with speed, brake, throttle for D3 coloring.
    Tries the requested year first, then falls back to recent years."""
    import datetime
    gp_name = CIRCUIT_GP_MAP.get(circuit_id.lower(), circuit_id)
    current_year = datetime.date.today().year
    years_to_try = [year] + [y for y in range(current_year - 1, current_year - 7, -1) if y != year]

    for try_year in years_to_try:
        try:
            schedule = fastf1.get_event_schedule(try_year)
            event = schedule[
                (schedule['RoundNumber'] > 0) & (
                    schedule['EventName'].str.contains(gp_name, case=False, na=False) |
                    schedule['Country'].str.contains(gp_name, case=False, na=False) |
                    schedule['Location'].str.contains(gp_name, case=False, na=False)
                )
            ]
            if event.empty:
                continue
            round_num = int(event.iloc[0]['RoundNumber'])
            if round_num == 0:
                continue
            session = fastf1.get_session(try_year, round_num, 'Q')
            session.load(laps=True, telemetry=True, weather=False, messages=False)
            fastest_lap = session.laps.pick_fastest()
            if fastest_lap is None or pd.isna(fastest_lap['LapTime']):
                continue
            telemetry = fastest_lap.get_telemetry()
            if telemetry.empty:
                continue
            step = max(1, len(telemetry) // 350)
            sampled = telemetry.iloc[::step]
            points = []
            for _, row in sampled.iterrows():
                x = _safe_val(row.get('X'))
                y = _safe_val(row.get('Y'))
                if x is None or y is None:
                    continue
                # Normalize brake to 0 or 100 so D3 scale works correctly
                raw_brake = row.get('Brake', 0)
                brake_val = 100 if raw_brake else 0
                points.append({
                    'x': x,
                    'y': y,
                    'speed': _safe_val(row.get('Speed')),
                    'brake': brake_val,
                    'throttle': _safe_val(row.get('Throttle'))
                })
            if points:
                logger.info(f"Heatmap loaded for {circuit_id} using year {try_year}")
                return points
        except Exception as e:
            logger.warning(f"Heatmap attempt failed ({circuit_id} {try_year}): {e}")
            continue
    # If all years fail, fall back to basic topology (layout)
    logger.warning(f"Heatmap: no telemetry found for {circuit_id}, falling back to topology.")
    return get_circuit_topology_by_id(circuit_id)


def summarise_degradation(laps, source: str) -> dict:
    """
    Tyre degradation per compound from long-run laps. Needs the columns Driver,
    LapNumber, LapTime_s, Compound, TyreLife and Stint.
    """
    deg_data = {}
    for compound in ['SOFT', 'MEDIUM', 'HARD']:
        comp_laps = laps[laps['Compound'] == compound].dropna(subset=['LapTime_s', 'TyreLife'])
        if len(comp_laps) < 3:
            continue
        
        deg_rates = []
        for driver in comp_laps['Driver'].unique():
            dr_laps = comp_laps[comp_laps['Driver'] == driver]
            for stint in dr_laps['Stint'].unique():
                dr_stint = dr_laps[dr_laps['Stint'] == stint].sort_values('LapNumber')
                if len(dr_stint) < 3:
                    continue
                x = dr_stint['TyreLife'].values.astype(float)
                y = dr_stint['LapTime_s'].values.astype(float)
                # Require at least some tyre age variation to get a meaningful slope
                if len(set(x)) < 2:
                    continue
                try:
                    slope, _ = np.polyfit(x, y, 1)
                    # Filter: only keep physically realistic degradation (not negative, not crazy high)
                    if np.isfinite(slope) and 0 < slope < 0.5:
                        deg_rates.append((slope, driver, len(dr_stint)))
                except Exception:
                    continue
        
        if not deg_rates:
            continue
        
        # IQR-based outlier rejection to remove anomalous stints
        slopes = np.array([d[0] for d in deg_rates])
        if len(slopes) >= 4:
            q1, q3 = np.percentile(slopes, 25), np.percentile(slopes, 75)
            iqr = q3 - q1
            valid = [(s, d, l) for (s, d, l) in deg_rates if q1 - 1.5 * iqr <= s <= q3 + 1.5 * iqr]
            if valid:
                deg_rates = valid
        
        all_slopes = [d[0] for d in deg_rates]
        avg_deg = float(np.mean(all_slopes))
        best_driver = sorted(deg_rates, key=lambda x: x[0])[0][1]
        total_laps = sum(d[2] for d in deg_rates)
        
        deg_data[compound] = {
            'val': round(avg_deg, 3),
            'best_driver': best_driver,
            'laps_analyzed': total_laps
        }
            
    # Strategy prediction based on median degradation levels
    soft_deg = deg_data.get('SOFT', {}).get('val', 0)
    med_deg = deg_data.get('MEDIUM', {}).get('val', 0)
    strategy = "2-Stop" if soft_deg > 0.12 or med_deg > 0.08 else "1-Stop"
        
    return {
        'degradation_s_per_lap': deg_data,
        'predicted_strategy': strategy,
        'note': f'FP2 long-run ML regression via {source} ({sum(d["laps_analyzed"] for d in deg_data.values())} total laps).'
    }


def get_fp2_degradation(year: int, round_num: int) -> dict:
    """Analyze FP2 long runs to compute tyre deg rate. Robust for 2021-2025."""
    try:
        session = fastf1.get_session(year, round_num, 'FP2')
        session.load(laps=True, telemetry=False, weather=False, messages=False)
        
        # 115% of median lap time filters slow/outlier laps while keeping high-fuel runs
        laps = session.laps.pick_quicklaps(1.15)
        
        # Ensure TyreLife is numeric and LapTime is timedelta
        laps = laps.copy()
        laps['LapTime_s'] = laps['LapTime'].dt.total_seconds()
        laps['TyreLife'] = pd.to_numeric(laps['TyreLife'], errors='coerce')
        return summarise_degradation(laps, 'FastF1')
    except Exception as e:
        logger.error(f"FP2 Deg error ({year} R{round_num}): {e}")
        return {'degradation_s_per_lap': {}, 'predicted_strategy': 'Unknown', 'note': 'Data unavailable for this session.'}
