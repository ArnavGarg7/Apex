"""
backend/services/model_service.py
Wraps the ML predict module for async use within FastAPI.
Handles lazy model loading and live data assembly for prediction.
"""
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Optional
from backend.services import openf1_service as openf1

logger = logging.getLogger(__name__)

_predictor = None
_board = {'expires': 0.0, 'rows': []}  # shared by all visitors
BOARD_TTL = 10
_weekends = {}  # meeting_key -> tyres used and practice pace before the race


def _get_predictor():
    global _predictor
    if _predictor is None:
        try:
            from ml.predict import models_loaded
            if models_loaded():
                _predictor = True
                logger.info("ML Predictor loaded successfully")
            else:
                logger.warning("ML Predictor loaded but models are missing.")
                _predictor = None
        except Exception as e:
            logger.warning(f"ML Predictor not available: {e}")
            _predictor = None
    return _predictor


async def predict_for_driver(session_key: int, driver_number: int) -> Optional[dict]:
    """
    Fetches live data for a driver and generates pit-stop prediction.
    Returns prediction dict or None if models or data unavailable.

    Data priority: the live relay during a session, otherwise OpenF1.
    """
    if _get_predictor() is None:
        return None

    from backend.services.signalr_service import cache
    live = None
    if not (cache.is_live and cache.is_populated):
        try:
            live = await _inputs_from_openf1(session_key, driver_number)
        except Exception as e:
            logger.warning(f"OpenF1 prediction path failed for driver {driver_number}: {e}")
    try:
        live = live or _inputs_from_signalr(driver_number)
        if not live:
            return None
        features, stints = live

        from ml.predict import predict_pit
        result = await asyncio.get_event_loop().run_in_executor(None, predict_pit, features)
        return {**result, 'stints': stints, 'total_laps': features['total_race_laps']}
    except Exception as e:
        logger.error(f"Prediction failed for driver {driver_number}: {e}")
        return None


async def live_board() -> list:
    """The pit forecast for every car still running, for the live pit board."""
    from backend.services.signalr_service import build_timing_response, cache
    if not (cache.is_live and cache.is_populated):
        return []
    if time.time() < _board['expires']:
        return _board['rows']
    _board['expires'] = time.time() + BOARD_TTL  # others keep the old rows meanwhile
    lines = (cache.get('TimingData') or {}).get('Lines') or {}
    rows = []
    for car in build_timing_response(cache):
        line = lines.get(str(car['driver_number'])) or {}
        if line.get('Retired') or line.get('Stopped'):
            continue
        result = await predict_for_driver(None, car['driver_number'])
        if result:
            rows.append({**{k: car[k] for k in ('driver_number', 'driver_code', 'team_name', 'position', 'compound', 'tyre_age')},
                         **{k: result[k] for k in ('should_pit', 'pit_confidence', 'recommended_compound', 'optimal_pit_lap')}})
    _board['rows'] = rows
    return rows


def _feature_row(stint_laps: list, compounds: list, tyre_age: int, meeting_name: str,
                 season: int, total_laps: Optional[int], lap_number: int, context: dict) -> dict:
    """
    Model inputs, using the same definitions as training (ml/features.py).
    stint_laps: this stint's laps so far, as {time_s, safety_car}, oldest first.
    compounds:  the tyre of every stint so far, current one last.
    context:    the other cars, from ml.features.race_context().
    """
    from ml.features import COMPOUND_MAP, circuit_key, get_pit_loss, lap_time_deltas, tyre_types_used
    circuit_id = circuit_key(meeting_name, season)
    deltas = lap_time_deltas([l['time_s'] for l in stint_laps], [l['safety_car'] for l in stint_laps])
    return {
        'lap_number':      lap_number,
        'tyre_age':        tyre_age,
        'compound_enc':    COMPOUND_MAP.get(str(compounds[-1]).upper(), -1),
        'lap_time_delta':  deltas[-1] if deltas else None,
        'sc_lap':          int(stint_laps[-1]['safety_car']) if stint_laps else 0,
        'circuit_id':      circuit_id,
        'total_race_laps': total_laps,
        'pit_loss_avg':    get_pit_loss(circuit_id),
        'tyre_types_used': tyre_types_used(compounds),
        **context,
    }


async def _weekend(meeting_key: int, race_key: int) -> Optional[dict]:
    """What practice and qualifying say about tyres. Downloaded once per race weekend."""
    if meeting_key not in _weekends:
        try:
            sessions, laps, stints = await openf1.get_weekend(meeting_key)
            if not laps or not stints:
                return None
            from ml.features import weekend_summary
            _weekends[meeting_key] = weekend_summary(
                stints, laps, race_key,
                {s['session_key'] for s in sessions if s.get('session_type') == 'Practice'},
                any(s.get('session_name') == 'Sprint' for s in sessions))
        except Exception as e:  # the models also work without it
            logger.warning(f'No practice data for meeting {meeting_key}: {e}')
    return _weekends.get(meeting_key)


async def _inputs_from_openf1(session_key, driver_number: int):
    """(features, stints) from OpenF1, or None when it has no laps."""
    all_laps = await openf1.get_lap_data(session_key)
    laps = [l for l in all_laps if l['driver_number'] == driver_number]
    if not laps:
        return None
    all_stints = await openf1.get_stints(session_key)
    raw_stints = sorted((s for s in all_stints if s['driver_number'] == driver_number),
                        key=lambda s: s.get('stint_number') or 0)
    if not raw_stints:
        return None
    sessions = await openf1.get_session_status(session_key)
    meeting = await openf1.get_meeting(sessions[-1]['meeting_key'])

    laps.sort(key=lambda l: l['lap_number'])
    lap_number = laps[-1]['lap_number']
    if laps[-1].get('lap_duration') is None and len(laps) > 1:
        lap_number -= 1  # the newest lap is still being driven
    from ml.features import (circuit_key, openf1_race_history, openf1_stints, race_context,
                             safety_car_laps, tyre_context)
    from ml.predict import race_laps
    season, meeting_name = sessions[-1].get('year') or 0, meeting.get('meeting_name', '')
    ends, stops = openf1_race_history(all_laps, all_stints)
    sc_laps = safety_car_laps(await openf1.get_race_control(session_key), lap_number)

    stint = raw_stints[-1]
    start = stint.get('lap_start') or 1
    stint_laps = [{'time_s': l.get('lap_duration'), 'safety_car': l['lap_number'] in sc_laps}
                  for l in laps if start <= l['lap_number'] <= lap_number]
    total_laps = race_laps(circuit_key(meeting_name, season))  # OpenF1 does not give the distance
    context = {
        **race_context(ends, stops, driver_number, lap_number),
        **tyre_context(ends, openf1_stints(all_stints), await _weekend(sessions[-1]['meeting_key'], session_key),
                       driver_number, lap_number, total_laps)}
    features = _feature_row(
        stint_laps, [s.get('compound') for s in raw_stints],
        (stint.get('tyre_age_at_start') or 0) + max(lap_number - start + 1, 0),
        meeting_name, season, total_laps, lap_number, context)
    stints = [{'compound': s.get('compound') or 'UNKNOWN', 'startLap': s.get('lap_start') or 1,
               'endLap': s.get('lap_end') or lap_number} for s in raw_stints]
    return features, stints


def _signalr_stints(app_line: dict) -> tuple:
    """(raw stints, [{compound, startLap, endLap}]) from one TimingAppData line."""
    raw = app_line.get('Stints') or {}
    raw = [s for s in (raw.values() if isinstance(raw, dict) else raw) if isinstance(s, dict)]
    # TotalLaps is the age of the tyre set; StartLaps is its age when it was fitted
    stints, first_lap = [], 1
    for s in raw:
        driven = max(int(s.get('TotalLaps') or 0) - int(s.get('StartLaps') or 0), 0)
        stints.append({'compound': s.get('Compound', 'UNKNOWN'),
                       'startLap': first_lap, 'endLap': first_lap + max(driven - 1, 0)})
        first_lap += driven
    return raw, stints


def _inputs_from_signalr(driver_number: int):
    """(features, stints) from the live relay cache, or None when it is empty."""
    from backend.services.signalr_service import cache
    num = str(driver_number)
    line = ((cache.get('TimingData') or {}).get('Lines') or {}).get(num) or {}
    app_lines = (cache.get('TimingAppData') or {}).get('Lines') or {}
    raw_stints, stints = _signalr_stints(app_lines.get(num) or {})
    if not raw_stints:
        return None

    lap_count = cache.get('LapCount') or {}
    # Laps this driver has completed; LapCount is the lap the LEADER is on
    lap_number = int(line.get('NumberOfLaps') or max(int(lap_count.get('CurrentLap') or 1) - 1, 0))

    info = cache.get('SessionInfo') or {}
    meeting = info.get('Meeting') or {}
    season = str(info.get('StartDate') or '')[:4]
    season = int(season) if season.isdigit() else datetime.now(timezone.utc).year

    from ml.features import circuit_key, race_context, tyre_context
    from ml.predict import race_laps
    total_laps = int(lap_count.get('TotalLaps') or 0) or race_laps(circuit_key(meeting.get('Name', ''), season))
    stops, runs = {}, {}
    for n, app_line in app_lines.items():
        if n.isdigit():
            raw, parsed = _signalr_stints(app_line or {})
            stops[int(n)] = [s['endLap'] for s in parsed[:-1]]
            runs[int(n)] = [{'compound': str(p['compound']).upper(), 'start': p['startLap'],
                             'age': int(r.get('StartLaps') or 0)} for r, p in zip(raw, parsed)]
    ends = cache.lap_end_times()
    # F1 and OpenF1 use the same meeting keys. OpenF1 may be closed during the race,
    # so this uses the practice data only if it was loaded before the start.
    context = {**race_context(ends, stops, driver_number, lap_number),
               **tyre_context(ends, runs, _weekends.get(meeting.get('Key')), driver_number, lap_number, total_laps)}

    features = _feature_row(
        [l for l in cache.lap_times(num) if stints[-1]['startLap'] <= l['lap'] <= lap_number],
        [s['compound'] for s in stints], int(raw_stints[-1].get('TotalLaps') or 0),
        meeting.get('Name', ''), season, total_laps, lap_number, context)
    return features, stints


async def preload_models():
    """Called on app startup to warm-load models."""
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _get_predictor)
