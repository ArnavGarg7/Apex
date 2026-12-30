"""
ml/features.py
Feature engineering for the pit-stop models.

This is the single source of truth for training (scripts/export_training_data.py,
ml/train.py) and live prediction (ml/predict.py, backend/services/model_service.py):
the feature lists, targets and every feature definition live here, so the two sides
cannot drift apart.

Every row describes what is known at the END of a completed lap.
"""
import math
from datetime import datetime
from typing import Iterable, Optional

import numpy as np
import pandas as pd

COMPOUND_MAP = {'SOFT': 0, 'MEDIUM': 1, 'HARD': 2, 'INTERMEDIATE': 3, 'WET': 4}
COMPOUND_DECODE = {v: k for k, v in COMPOUND_MAP.items()}

# F1 track status codes: 4 = safety car, 6 = virtual safety car, 7 = VSC ending
SAFETY_CAR_CODES = {'4', '6', '7'}

# --- One feature list per model -----------------------------------------------
RACE_CONTEXT = ['gap_ahead', 'gap_behind', 'rivals_pitted', 'cars_pitted']  # see race_context()
FEATURES = {
    'pit': ['lap_number', 'tyre_age', 'compound_enc', 'lap_time_delta', 'sc_lap',
            'circuit_id_enc', 'total_race_laps', 'pit_loss_avg', 'tyre_types_used', *RACE_CONTEXT],
    'compound': ['lap_number', 'tyre_age', 'compound_enc', 'sc_lap',
                 'circuit_id_enc', 'total_race_laps', 'tyre_types_used'],
    'window': ['lap_number', 'tyre_age', 'compound_enc', 'lap_time_delta', 'sc_lap',
               'circuit_id_enc', 'total_race_laps', 'pit_loss_avg', 'tyre_types_used', *RACE_CONTEXT],
}
TARGETS = {
    'pit': 'pitted_next_lap',         # 1 if the driver stops for tyres on the next lap
    'compound': 'next_compound_enc',  # compound fitted at the next stop
    'window': 'laps_to_stop',         # laps from now until the in-lap of the next stop
}
# Used to split and inspect the data. Never model inputs.
ID_COLUMNS = ['season', 'round', 'race', 'driver', 'driver_number', 'stint', 'circuit_id']

# --- Circuits -----------------------------------------------------------------

_EVENT_ALIASES = {
    'mexican': 'mexico_city', 'brazilian': 'são_paulo',
    'styrian': 'austrian', '70th_anniversary': 'british',
}
PIT_LOSS_BY_CIRCUIT = {'monaco': 24.0, 'singapore': 23.0, 'abu_dhabi': 20.0}
DEFAULT_PIT_LOSS = 22.0


def circuit_key(event_name: str, season: int) -> str:
    """'Bahrain Grand Prix' -> 'bahrain'. Same key for the same track across seasons."""
    key = str(event_name).lower().replace('grand prix', '').strip().replace(' ', '_')
    if key == 'spanish':  # the Spanish GP moved to Madrid in 2026
        return 'madrid' if season >= 2026 else 'barcelona'
    return _EVENT_ALIASES.get(key, key)


def get_pit_loss(circuit_id: str) -> float:
    return PIT_LOSS_BY_CIRCUIT.get(circuit_id, DEFAULT_PIT_LOSS)


# --- Feature definitions shared with the live site ----------------------------

def is_safety_car(track_status) -> bool:
    """A lap can carry several codes, e.g. '24' = yellow flag, then safety car."""
    return any(code in SAFETY_CAR_CODES for code in str(track_status))


def safety_car_laps(messages: list, last_lap: int) -> set:
    """Laps run (even partly) behind a safety car or VSC, from race control messages."""
    laps, start = set(), None
    for m in sorted(messages, key=lambda m: m.get('date') or ''):
        text, lap = (m.get('message') or '').upper(), m.get('lap_number')
        if not lap:
            continue
        safety_car = m.get('category') == 'SafetyCar'
        # A red flag ends the period too, with no 'IN THIS LAP' message. 2026 data
        # has no RED flag rows, so the resume notice is used as well.
        stopped = m.get('flag') == 'RED' or 'RACE WILL RESUME' in text
        if safety_car and 'DEPLOYED' in text:
            start = lap if start is None else start
        elif start is not None and (stopped or (safety_car and ('ENDING' in text or 'IN THIS LAP' in text))):
            laps.update(range(start, lap + 1))
            start = None
    if start is not None:
        laps.update(range(start, last_lap + 1))
    return laps


def lap_time_deltas(lap_times: Iterable[Optional[float]], safety_car: Iterable[bool]) -> list:
    """
    Seconds off the best clean lap of the stint SO FAR, for each lap of one stint.
    Only looks backwards. NaN until the stint has a clean timed lap.
    """
    best, deltas = math.nan, []
    for lap_time, sc in zip(lap_times, safety_car):
        seconds = math.nan if lap_time is None else float(lap_time)
        if not sc and not math.isnan(seconds):
            best = seconds if math.isnan(best) else min(best, seconds)
        deltas.append(seconds - best)
    return deltas


def tyre_types_used(compounds: Iterable) -> int:
    """Different compounds used so far. Dry races require at least two."""
    return len({str(c).upper() for c in compounds} & set(COMPOUND_MAP))


RIVAL_GAP_S = 5.0
RECENT_LAPS = 3


def race_context(ends: dict, stops: dict, driver, lap: int) -> dict:
    """
    The other cars, as known at the moment `driver` completes `lap`.

    ends:  {driver: {lap: time the lap was completed, in seconds}}
    stops: {driver: [laps that ended in the pits]}

    gap_ahead     - seconds to the car ahead at this line crossing (None for the leader)
    gap_behind    - seconds to the car behind at the PREVIOUS crossing, because the
                    car behind has not completed this lap yet
    rivals_pitted - cars that stopped in our last 3 laps and were within 5 s of us
    cars_pitted   - all cars that stopped in our last 3 laps
    """
    own = ends.get(driver, {})
    now, previous = own.get(lap), own.get(lap - 1)
    if now is None:
        return dict.fromkeys(RACE_CONTEXT)
    since = own.get(lap - RECENT_LAPS, -math.inf)
    ahead, behind, rivals, cars = [], [], 0, 0
    for other, laps in ends.items():
        if other == driver:
            continue
        if lap in laps and laps[lap] < now:
            ahead.append(now - laps[lap])
        if previous is not None and previous < laps.get(lap - 1, -math.inf) <= now:
            behind.append(laps[lap - 1] - previous)
        recent = [s for s in stops.get(other, []) if since < laps.get(s, math.inf) <= now]
        if recent:  # count each car once
            cars += 1
            before = laps.get(recent[-1] - 1), own.get(recent[-1] - 1)
            if None not in before and abs(before[0] - before[1]) <= RIVAL_GAP_S:
                rivals += 1
    return {'gap_ahead': min(ahead, default=None), 'gap_behind': min(behind, default=None),
            'rivals_pitted': rivals, 'cars_pitted': cars}


def race_distance(laps: list) -> int:
    """
    Laps in the race: the highest lap that at least three cars completed. OpenF1
    sometimes logs an extra cool-down lap for a car or two after the flag.
    """
    cars = {}
    for l in laps:
        if l.get('lap_duration'):
            cars.setdefault(l['lap_number'], set()).add(l['driver_number'])
    return max(lap for lap, drivers in cars.items() if len(drivers) >= min(3, len(set.union(*cars.values()))))


def openf1_race_history(laps: list, stints: list) -> tuple:
    """(ends, stops) for race_context(), from OpenF1 laps and stints of all drivers."""
    ends, starts, stops = {}, {}, {}
    for l in laps:
        if l.get('date_start'):
            start = datetime.fromisoformat(l['date_start'].replace('Z', '+00:00')).timestamp()
            starts[l['driver_number'], l['lap_number']] = start
            if l.get('lap_duration'):
                ends.setdefault(l['driver_number'], {})[l['lap_number']] = start + l['lap_duration']
    for (driver, lap), start in starts.items():  # a lap ends where the next one starts
        ends.setdefault(driver, {}).setdefault(lap - 1, start)
    last = {}
    for s in sorted(stints, key=lambda s: s.get('stint_number') or 0):
        if s.get('lap_end'):
            if s['driver_number'] in last:
                stops.setdefault(s['driver_number'], []).append(last[s['driver_number']])
            last[s['driver_number']] = s['lap_end']
    return ends, stops


# --- Training rows ------------------------------------------------------------

def engineer_features(laps_df: pd.DataFrame, circuit_id: str, total_race_laps: int,
                      pit_loss_avg: float = DEFAULT_PIT_LOSS) -> pd.DataFrame:
    """
    One row per racing lap for ONE driver in ONE race.

    Required columns: LapNumber, Compound, TyreLife, LapTime, TrackStatus,
    PitInTime, Stint.
    """
    laps = laps_df.sort_values('LapNumber').reset_index(drop=True)
    out = pd.DataFrame({
        'lap_number':      laps['LapNumber'].astype(int),
        'stint':           laps['Stint'],
        'compound_raw':    laps['Compound'],
        'compound_enc':    laps['Compound'].astype(str).str.upper().map(COMPOUND_MAP).fillna(-1).astype(int),
        'tyre_age':        laps['TyreLife'].fillna(0).astype(int),
        'sc_lap':          laps['TrackStatus'].map(is_safety_car).astype(int),
        'circuit_id':      circuit_id,
        'total_race_laps': total_race_laps,
        'pit_loss_avg':    pit_loss_avg,
    })

    out['lap_time_delta'] = np.nan
    seconds = laps['LapTime'].dt.total_seconds()
    for _, idx in out.groupby('stint', dropna=False).groups.items():
        out.loc[idx, 'lap_time_delta'] = lap_time_deltas(seconds[idx], out.loc[idx, 'sc_lap'] == 1)

    used = laps['Compound'].tolist()
    out['tyre_types_used'] = [tyre_types_used(used[:i + 1]) for i in range(len(used))]

    # A tyre stop is an in-lap followed by a new stint. This leaves out
    # retirements into the garage and drive-through penalties.
    is_stop = (laps['PitInTime'].notna()
               & laps['Stint'].shift(-1).notna()
               & (laps['Stint'].shift(-1) != laps['Stint']))
    next_stop_lap = out['lap_number'].where(is_stop).bfill()
    next_compound = out['compound_enc'].shift(-1).where(is_stop).bfill()

    out['laps_to_stop'] = next_stop_lap - out['lap_number']  # NaN in the final stint
    out['next_compound_enc'] = next_compound.where(next_compound >= 0)
    out['pitted_next_lap'] = (out['laps_to_stop'] == 1).astype(int)

    # On the in-lap itself the driver is already in the pits: nothing to predict
    return out[laps['PitInTime'].isna()].reset_index(drop=True)
