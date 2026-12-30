"""
scripts/simulate_live.py
Play a recorded race through the live-timing path, exactly as F1 would send it.

Shows the Live Timing and Strategy pages working without waiting for a race weekend,
and lets the tests check that live predictions match the ones from recorded data.

Usage, with the backend running on this computer:
  python -m scripts.simulate_live --race 2026-23 --speed 30
"""
import argparse
import json
import os
import time
from datetime import datetime, timezone

from ml.features import openf1_race_history, openf1_stints, race_distance, safety_car_laps


def utc(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def lap_text(seconds: float) -> str:
    return f'{int(seconds // 60)}:{seconds % 60:06.3f}'


def frames(raw: dict, info: dict):
    """
    Yields (time, message). The first message is the snapshot F1 sends to a new
    listener, where tyre stints are a LIST. Later messages only hold what changed,
    and address list items by number: {"Stints": {"1": {"TotalLaps": 5}}}.
    """
    total = race_distance(raw['laps'])
    laps = [l for l in raw['laps'] if l['lap_number'] <= total]
    ends, _ = openf1_race_history(laps, raw['stints'])
    stints = openf1_stints(raw['stints'])
    times = {(l['driver_number'], l['lap_number']): l.get('lap_duration') for l in laps}
    slow = safety_car_laps(raw['race_control'], total)
    drivers = {d['driver_number']: d for d in raw['drivers'] if d['driver_number'] in stints}

    def stint(s, driven):
        return {'Compound': s['compound'], 'New': str(s['age'] == 0).lower(),
                'StartLaps': s['age'], 'TotalLaps': s['age'] + driven}

    start = min(min(e.values()) for e in ends.values()) - 1
    yield start, {'type': 'snapshot', 'result': {
        'SessionInfo': {'Key': info['session_key'], 'Name': 'Race', 'StartDate': utc(start)[:19],
                        'Meeting': {'Key': info.get('meeting_key'), 'Name': info['name']}},
        'SessionStatus': {'Status': 'Started'}, 'TrackStatus': {'Status': '1'},
        'LapCount': {'CurrentLap': 1, 'TotalLaps': total},
        'DriverList': {str(n): {'Tla': d['name_acronym'], 'FullName': d['full_name'], 'TeamName': d['team_name'],
                                'TeamColour': d.get('team_colour') or ''} for n, d in drivers.items()},
        'TimingData': {'Lines': {str(n): {'NumberOfLaps': 0, 'Position': str(i)} for i, n in enumerate(drivers, 1)}},
        'TimingAppData': {'Lines': {str(n): {'Stints': [stint(stints[n][0], 0)]} for n in drivers}},
    }}

    leader_at = {}  # lap -> when the first car completed it
    for n in drivers:
        for lap, end in ends.get(n, {}).items():
            leader_at[lap] = min(end, leader_at.get(lap, end))
    crossings = sorted((end, n, lap) for n in drivers for lap, end in ends.get(n, {}).items() if 1 <= lap <= total)
    # A car that stops before the winner finishes has retired; F1 says so a little later
    retired = sorted((max(ends[n].values()) + 100, n) for n in drivers if max(ends[n].values()) < leader_at[total] - 100)
    done, status = {}, '1'
    for end, n, lap in crossings:
        while retired and retired[0][0] <= end:
            at, car = retired.pop(0)
            yield end, {'type': 'feed', 'args': ['TimingData', {'Lines': {str(car): {'Retired': True}}}, utc(at)]}
        done[n] = lap
        if end == leader_at[lap]:
            now = '4' if lap in slow else '1'
            if now != status:
                status = now
                yield end, {'type': 'feed', 'args': ['TrackStatus', {'Status': status}, utc(end)]}
            yield end, {'type': 'feed', 'args': ['LapCount', {'CurrentLap': min(lap + 1, total)}, utc(end)]}
        order = sorted((m for m in done if ends[m].get(done[m])), key=lambda m: (-done[m], ends[m][done[m]]))
        line = {'NumberOfLaps': lap, 'Position': str(order.index(n) + 1),
                'GapToLeader': f'LAP {lap}' if end == leader_at[lap] else f'+{end - leader_at[lap]:.3f}'}
        if times.get((n, lap)):
            line['LastLapTime'] = {'Value': lap_text(times[n, lap])}
        yield end, {'type': 'feed', 'args': ['TimingData', {'Lines': {str(n): line}}, utc(end)]}
        for i, s in enumerate(stints[n]):
            if s['start'] <= lap <= s['end']:
                change = {str(i): {'TotalLaps': s['age'] + lap - s['start'] + 1}}
                if lap == s['end'] and i + 1 < len(stints[n]):  # new tyres in the pit lane
                    yield end, {'type': 'feed', 'args': ['TimingAppData', {'Lines': {str(n): {'Stints': change}}}, utc(end)]}
                    change = {str(i + 1): stint(stints[n][i + 1], 0)}
                yield end + 0.001, {'type': 'feed', 'args': ['TimingAppData', {'Lines': {str(n): {'Stints': change}}}, utc(end)]}
    yield crossings[-1][0] + 5, {'type': 'feed', 'args': ['SessionStatus', {'Status': 'Finished'}, utc(crossings[-1][0] + 5)]}


def recorded(race: str) -> tuple:
    """(raw data, info) of a race that scripts/export_openf1.py has downloaded."""
    season, round_num = (int(part) for part in race.split('-'))
    with open('./data/openf1/index.json', encoding='utf-8') as f:
        info = next(i for i in json.load(f) if (i['season'], i['round']) == (season, round_num))
    with open(f"./data/openf1/{info['session_key']}.json", encoding='utf-8') as f:
        return json.load(f), info


def main():
    import requests
    parser = argparse.ArgumentParser()
    parser.add_argument('--race', default='2026-23', help='season-round, e.g. 2026-23')
    parser.add_argument('--speed', type=float, default=30, help='30 = a two-hour race in four minutes')
    parser.add_argument('--backend', default='http://localhost:8001')
    args = parser.parse_args()
    if not args.backend.startswith(('http://localhost', 'http://127.0.0.1')):
        raise SystemExit('Only a backend on this computer: visitors must not see a fake live race.')

    from backend.config import get_settings
    secret = os.environ.get('LIVE_INGEST_SECRET') or get_settings().LIVE_INGEST_SECRET
    if not secret:
        raise SystemExit('Set LIVE_INGEST_SECRET to the same value for the backend and this script.')
    raw, info = recorded(args.race)
    session = requests.Session()
    session.headers['X-Ingest-Secret'] = secret
    clock = None
    for at, message in frames(raw, info):
        if clock is not None:
            time.sleep(max(at - clock, 0) / args.speed)
        clock = at
        session.post(f'{args.backend}/api/live/ingest', json=message, timeout=30).raise_for_status()
        if message.get('args', [''])[0] == 'LapCount':
            print(f"{info['name']}: lap {message['args'][1]['CurrentLap']}")


if __name__ == '__main__':
    main()
