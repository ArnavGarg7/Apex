"""
scripts/update_laps.py
A real qualifying lap for every circuit, for the 3D Track Flyover.

Writes frontend/public/data/laps/{circuit}.json from OpenF1: car position with height,
speed, pedals and gear. Only circuits without a real lap are downloaded, so tracks
that are new to the data (Portimão and Istanbul in 2027) fill in after their first race.

Usage: python -m scripts.update_laps
"""
import json
import os
from datetime import datetime, timedelta, timezone

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d

CIRCUITS = './frontend/public/data/circuits.json'
OUT_DIR = './frontend/public/data/laps'
STEP = 0.2  # seconds between points
MAX_MISMATCH = 7  # km/h
IDS = {  # OpenF1 circuit_short_name -> our circuit id
    'Sakhir': 'bahrain', 'Jeddah': 'saudi_arabia', 'Melbourne': 'australia', 'Suzuka': 'japan',
    'Shanghai': 'china', 'Miami': 'miami', 'Imola': 'imola', 'Monte Carlo': 'monaco',
    'Montreal': 'canada', 'Catalunya': 'spain', 'Spielberg': 'austria', 'Silverstone': 'silverstone',
    'Hungaroring': 'hungary', 'Spa-Francorchamps': 'spa', 'Zandvoort': 'zandvoort', 'Monza': 'monza',
    'Baku': 'baku', 'Singapore': 'singapore', 'Austin': 'austin', 'Mexico City': 'mexico',
    'Interlagos': 'brazil', 'Las Vegas': 'vegas', 'Lusail': 'qatar', 'Yas Marina Circuit': 'abu_dhabi',
    'Kuala Lumpur': 'sepang', 'Madring': 'madrid', 'Madrid': 'madrid', 'Portimao': 'portimao', 'Portimão': 'portimao',
    'Algarve': 'portimao', 'Istanbul': 'istanbul',
}


def forward_only(p: np.ndarray) -> np.ndarray:
    """Drop repeated points and points that jump backwards along the track."""
    kept = [p[0]]
    for i in range(1, len(p)):
        step = p[i, 1:3] - kept[-1][1:3]
        if np.hypot(*step) < 10:  # less than a metre
            continue
        if len(kept) > 1:
            before = kept[-1][1:3] - kept[-2][1:3]
            if np.dot(step, before) < -0.5 * np.hypot(*step) * np.hypot(*before):
                continue
        kept.append(p[i])
    return np.array(kept)


def build_lap(position: list, car: list, lap_time: float) -> list:
    """
    position: [[ms since the lap started, x, y, z]] in decimetres
    car:      [[ms, speed, throttle, brake, gear]]
    Returns [[x, y, z, speed, throttle, brake, gear]] every 0.2 s.

    The position feed is only about 4 times a second and its clock jitters, which makes
    a car stutter. So the shape of the track comes from the positions, and the movement
    along it from the speed, pulled gently towards the measured positions.
    """
    p = np.array(sorted({row[0]: row for row in position}.values()), dtype=float)
    c = np.array(sorted({row[0]: row for row in car}.values()), dtype=float)
    p = forward_only(p)
    chord = np.r_[0, np.cumsum(np.hypot(*np.diff(p[:, 1:3], axis=0).T))]
    shape = CubicSpline(chord, np.c_[p[:, 1:3], gaussian_filter1d(p[:, 3], 1.5)])

    # Only the part between crossing the line twice
    first, last = np.interp([0, lap_time * 1000], p[:, 0], chord)
    track = shape(np.arange(first, last, 10.0))
    along = np.r_[0, np.cumsum(np.hypot(*np.diff(track[:, :2], axis=0).T))]
    fine = np.arange(0, lap_time + 0.01, 0.02)
    measured = np.clip(np.interp(fine * 1000, p[:, 0], chord) - first, 0, along[-1])
    speed = np.interp(fine, c[:, 0] / 1000, gaussian_filter1d(c[:, 1], 0.7))
    driven = np.r_[0, np.cumsum((speed[1:] + speed[:-1]) / 2 / 3.6 * 10 * np.diff(fine))]
    driven *= along[-1] / driven[-1]
    distance = driven + gaussian_filter1d(measured - driven, 2.0 / 0.02, mode='nearest')
    distance = np.maximum.accumulate(np.clip(distance, 0, along[-1]))

    times = np.arange(0, lap_time, STEP)
    at = np.interp(times, fine, distance)
    points = np.c_[[np.interp(at, along, track[:, i]) for i in range(3)]].T
    # Start and finish are the same spot: spread the small mismatch over the whole lap
    gap = track[-1] - track[0]
    points -= np.outer(at / along[-1], gap)
    points[:, 2] -= points[:, 2].min()

    ms = times * 1000
    nearest = np.abs(c[:, 0][None, :] - ms[:, None]).argmin(axis=1)
    out = []
    for i, (x, y, z) in enumerate(points):
        throttle = float(np.interp(ms[i], c[:, 0], np.minimum(c[:, 2], 100)))
        out.append([round(x), round(y), round(z), round(float(np.interp(times[i], fine, speed))),
                    round(throttle), int(c[nearest[i], 3] > 0), int(c[nearest[i], 4])])
    return out


def mismatch(points: list) -> float:
    """Average difference in km/h between the shown speed and the movement. Real laps: 2-6."""
    p = np.array(points, dtype=float)
    moved = np.hypot(*np.diff(p[:, :2], axis=0).T) / 10 / STEP * 3.6
    return float(np.abs(moved - (p[1:, 3] + p[:-1, 3]) / 2).mean())


def layout_only(topology: list) -> list:
    """An outline without any lap data: evenly spaced and flat. Speeds stay empty."""
    p = np.array([[q['x'], q['y']] for q in topology], dtype=float)
    along = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    even = np.arange(0, along[-1], 120.0)
    shape = CubicSpline(along, np.r_[p[:-1], p[:1]], bc_type='periodic')
    return [[round(x), round(y), 0, None, None, None, None] for x, y in shape(even)]


def save(circuit: str, lap: dict):
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, f'{circuit}.json'), 'w', encoding='utf-8') as f:
        json.dump(lap, f, ensure_ascii=False, separators=(',', ':'))


def missing() -> set:
    """Circuits without a real lap."""
    out = set()
    for circuit in set(IDS.values()):
        path = os.path.join(OUT_DIR, f'{circuit}.json')
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                if json.load(f)['lap_time']:
                    continue
        out.add(circuit)
    return out


def download(session: dict, get) -> dict:
    """The fastest lap of a qualifying session that has complete data, or None."""
    key = session['session_key']
    laps = [l for l in get('laps', session_key=key)
            if l.get('lap_duration') and l.get('date_start') and not l.get('is_pit_out_lap')]
    names = {d['driver_number']: d['full_name'] for d in get('drivers', session_key=key)}
    for lap in sorted(laps, key=lambda l: l['lap_duration'])[:8]:
        start = datetime.fromisoformat(lap['date_start'].replace('Z', '+00:00'))
        window = {'session_key': key, 'driver_number': lap['driver_number'],
                  'date>': (start - timedelta(seconds=1.5)).isoformat(),
                  'date<': (start + timedelta(seconds=lap['lap_duration'] + 1.5)).isoformat()}

        def ms(row):
            return round((datetime.fromisoformat(row['date'].replace('Z', '+00:00')) - start).total_seconds() * 1000)
        position = [[ms(r), r['x'], r['y'], r['z']] for r in get('location', **window)]
        car = [[ms(r), r['speed'], r['throttle'], r['brake'], r['n_gear']] for r in get('car_data', **window)]
        if len(position) < 200 or len(car) < 200:
            continue
        points = build_lap(position, car, lap['lap_duration'])
        if mismatch(points) < MAX_MISMATCH:  # F1's speed feed sometimes fails for a few seconds
            return {'driver': names.get(lap['driver_number'], '').title(), 'year': session['year'],
                    'lap_time': lap['lap_duration'], 'step': STEP, 'points': points}
    return None


def main():
    from scripts.export_openf1 import get
    wanted, now = missing(), datetime.now(timezone.utc)
    if not wanted:
        print('Every circuit has a real lap')
        return
    for session in get('sessions', year=now.year, session_name='Qualifying'):
        circuit = IDS.get(session['circuit_short_name'])
        ended = datetime.fromisoformat(session['date_end'].replace('Z', '+00:00'))
        if circuit in wanted and not session.get('is_cancelled') and ended + timedelta(hours=6) < now:
            lap = download(session, get)
            if lap:
                save(circuit, lap)
                print(f"{circuit}: {lap['driver']}, {lap['lap_time']} s")


if __name__ == '__main__':
    main()
