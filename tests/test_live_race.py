"""A recorded race sent through the live path must give the same forecasts as the replay."""
import asyncio
import json

import pytest

from backend.services import model_service, signalr_service
from backend.services import openf1_service as openf1
from ml import predict
from scripts.simulate_live import frames

LAPS, LAP_S = 24, 90.0


def race():
    """Three cars; every car goes from medium to hard, on laps 9, 11 and 13."""
    raw = {'laps': [], 'stints': [], 'drivers': [], 'race_control': []}
    for i, car in enumerate((4, 16, 44)):
        raw['drivers'].append({'driver_number': car, 'name_acronym': f'D{car}', 'full_name': f'Driver {car}', 'team_name': 'Ferrari'})
        stop = 9 + 2 * i
        for n, (first, last, tyre) in enumerate(((1, stop, 'MEDIUM'), (stop + 1, LAPS, 'HARD')), 1):
            raw['stints'].append({'driver_number': car, 'stint_number': n, 'lap_start': first, 'lap_end': last,
                                  'compound': tyre, 'tyre_age_at_start': 0})
        for lap in range(1, LAPS + 1):
            seconds = (lap - 1) * LAP_S + i * 3
            raw['laps'].append({'driver_number': car, 'lap_number': lap, 'lap_duration': LAP_S,
                                'date_start': f'2026-12-06T13:{int(seconds // 60):02d}:{seconds % 60:06.3f}+00:00'})
    return raw


@pytest.fixture
def live(monkeypatch):
    cache = signalr_service.LiveTimingCache()
    monkeypatch.setattr(signalr_service, 'cache', cache)
    monkeypatch.setattr(model_service, '_board', {'expires': 0.0, 'rows': []})

    async def blocked(*args):
        raise AssertionError('OpenF1 is closed during a live race and must not be asked')
    monkeypatch.setattr(openf1, 'get_lap_data', blocked)
    return cache


def play(cache, until):
    service = signalr_service.F1SignalRService(cache)
    for _, message in frames(race(), {'session_key': 1, 'name': 'Abu Dhabi Grand Prix'}):
        message = json.loads(json.dumps(message))  # what the relay really sends
        if message['type'] == 'snapshot':
            service.ingest_snapshot(message['result'])
        else:
            service.ingest_feed(message['args'])
        if cache.get('LapCount').get('CurrentLap') == until:
            break


def test_updates_do_not_wipe_the_tyres_from_the_snapshot(live):
    play(live, until=6)
    stints = live.get('TimingAppData')['Lines']['4']['Stints']
    assert stints['0']['Compound'] == 'MEDIUM' and stints['0']['TotalLaps'] >= 4


def test_messages_from_race_control_are_kept(live):
    live.update('RaceControlMessages', {'Messages': [{'Message': 'GREEN'}, {'Message': 'YELLOW'}]})
    live.update('RaceControlMessages', {'Messages': {'2': {'Message': 'CLEAR'}}})
    assert [m['message'] for m in signalr_service.build_race_control_response(live)] == ['GREEN', 'YELLOW', 'CLEAR']


def test_live_features_after_a_stop(live, monkeypatch):
    rows = []
    monkeypatch.setattr(model_service, '_get_predictor', lambda: True)
    monkeypatch.setattr(predict, 'predict_pit', lambda row: rows.append(row) or {})
    play(live, until=16)
    out = asyncio.run(model_service.predict_for_driver(None, 4))
    row = rows[0]
    assert (row['lap_number'], row['tyre_age'], row['compound_enc'], row['tyre_types_used']) == (14, 5, 2, 2)
    assert row['total_race_laps'] == LAPS and row['circuit_id'] == 'abu_dhabi'
    assert row['cars_pitted'] == 2 and row['fitted_hard'] == 1.0
    assert out['stints'] == [{'compound': 'MEDIUM', 'startLap': 1, 'endLap': 9}, {'compound': 'HARD', 'startLap': 10, 'endLap': 14}]


def test_pit_board(live, monkeypatch):
    assert asyncio.run(model_service.live_board()) == []  # no race
    play(live, until=6)
    live.update('TimingData', {'Lines': {'44': {'Retired': True}}})
    board = asyncio.run(model_service.live_board())
    assert [r['driver_code'] for r in board] == ['D4', 'D16']
    assert all(0 < r['pit_confidence'] < 1 and r['compound'] == 'MEDIUM' for r in board)
    monkeypatch.setattr(model_service, 'predict_for_driver', None)
    assert asyncio.run(model_service.live_board()) == board  # shared for a few seconds
