"""The live site must send the models the same features they were trained on."""
import asyncio

import pytest

from backend.services import model_service, signalr_service
from backend.services import openf1_service as openf1
from ml import predict
from ml.features import FEATURES

RESPONSE = {'should_pit': True, 'pit_confidence': 0.8, 'recommended_compound': 'HARD',
            'compound_probabilities': {'HARD': 1.0}, 'optimal_pit_lap': 20, 'shap_values': {'tyre_age': 0.4}}


@pytest.fixture
def sent(monkeypatch):
    """Captures the feature row that reaches the models."""
    rows = []
    monkeypatch.setattr(model_service, '_get_predictor', lambda: True)
    monkeypatch.setattr(model_service, '_weekends', {})
    monkeypatch.setattr(predict, 'race_laps', lambda circuit: 57)
    monkeypatch.setattr(predict, 'predict_pit', lambda row: rows.append(row) or dict(RESPONSE))
    return rows


def answers(monkeypatch, **data):
    for name, value in data.items():
        async def fake(*args, _value=value):
            return _value
        monkeypatch.setattr(openf1, name, fake)


def test_openf1_inputs(monkeypatch, sent):
    answers(
        monkeypatch,
        get_lap_data=[{'driver_number': car, 'lap_number': n, 'lap_duration': 90.0 + n * 0.1 if n < 16 else None,
                       'date_start': f'2026-12-06T13:{n:02d}:{second:02d}+00:00'}
                      for car, second in ((4, 10), (16, 8), (44, 13)) for n in range(1, 17)],
        get_stints=[{'driver_number': 4, 'stint_number': 1, 'lap_start': 1, 'lap_end': 10, 'compound': 'SOFT', 'tyre_age_at_start': 3},
                    {'driver_number': 4, 'stint_number': 2, 'lap_start': 11, 'lap_end': 16, 'compound': 'HARD', 'tyre_age_at_start': 0},
                    {'driver_number': 16, 'stint_number': 1, 'lap_start': 1, 'lap_end': 14, 'compound': 'SOFT', 'tyre_age_at_start': 0},
                    {'driver_number': 16, 'stint_number': 2, 'lap_start': 15, 'lap_end': 16, 'compound': 'HARD', 'tyre_age_at_start': 0}],
        get_session_status=[{'meeting_key': 1, 'year': 2026}],
        get_meeting={'meeting_name': 'Abu Dhabi Grand Prix'},
        get_weekend=([{'session_key': 9, 'session_type': 'Qualifying'}], [{'session_key': 9, 'driver_number': 4}],
                     [{'session_key': 9, 'driver_number': 4, 'compound': 'SOFT', 'tyre_age_at_start': 0}] * 5),
        get_race_control=[{'category': 'SafetyCar', 'message': 'VSC DEPLOYED', 'lap_number': 15, 'date': '1'}],
    )
    out = asyncio.run(model_service.predict_for_driver(1, 4))
    row = sent[0]
    assert (row['lap_number'], row['tyre_age'], row['compound_enc'], row['sc_lap']) == (15, 5, 2, 1)
    assert row['circuit_id'] == 'abu_dhabi' and row['total_race_laps'] == 57 and row['pit_loss_avg'] == 20.0
    assert row['lap_time_delta'] == pytest.approx(0.4)
    assert row['gap_ahead'] == pytest.approx(2) and row['gap_behind'] == pytest.approx(3)
    assert (row['rivals_pitted'], row['cars_pitted'], row['tyre_types_used']) == (1, 1, 2)
    # 5 of 8 soft sets went in qualifying, 1 of 2 hard sets was fitted on lap 11
    assert (row['new_soft'], row['new_medium'], row['new_hard'], row['laps_left']) == (3, 3, 1, 42)
    assert row['fitted_hard'] == 1.0  # car 16 stopped a lap ago
    assert set().union(*FEATURES.values()) - {'circuit_id_enc'} <= set(row)
    assert out['stints'][1] == {'compound': 'HARD', 'startLap': 11, 'endLap': 16} and out['total_laps'] == 57


def test_live_relay_inputs(monkeypatch, sent):
    answers(monkeypatch, get_lap_data=[])  # OpenF1 is blocked during live sessions
    cache = signalr_service.LiveTimingCache()
    monkeypatch.setattr(signalr_service, 'cache', cache)
    cache.update('SessionInfo', {'Key': 1, 'StartDate': '2026-12-06T17:00:00', 'Meeting': {'Name': 'Monaco Grand Prix'}})
    cache.update('LapCount', {'CurrentLap': 14, 'TotalLaps': 78})
    cache.update('TrackStatus', {'Status': '1'})
    cache.update('TimingAppData', {'Lines': {'4': {'Stints': {
        '0': {'Compound': 'SOFT', 'StartLaps': 3, 'TotalLaps': 13},
        '1': {'Compound': 'MEDIUM', 'StartLaps': 0, 'TotalLaps': 3}}}}})
    service = signalr_service.F1SignalRService(cache)
    for lap, time in ((10, '1:10.0'), (11, '1:16.0'), (12, '1:15.0'), (13, '1:15.5')):
        for car, second in (('16', 1), ('4', 3), ('44', 7)):  # sent the way the relay sends them
            line = {car: {'NumberOfLaps': lap, 'LastLapTime': {'Value': time}}}
            service.ingest_feed(['TimingData', {'Lines': line}, f'2026-12-06T13:{lap}:{second:02d}.250Z'])
    out = asyncio.run(model_service.predict_for_driver(1, 4))
    row = sent[0]
    assert (row['lap_number'], row['tyre_age'], row['compound_enc'], row['total_race_laps']) == (13, 3, 1, 78)
    assert row['circuit_id'] == 'monaco' and row['lap_time_delta'] == pytest.approx(0.5)
    assert row['gap_ahead'] == pytest.approx(2) and row['gap_behind'] == pytest.approx(4)
    assert row['laps_left'] == 65 and row['new_soft'] is None  # practice data was never loaded
    assert set().union(*FEATURES.values()) - {'circuit_id_enc'} <= set(row)
    assert out['stints'] == [{'compound': 'SOFT', 'startLap': 1, 'endLap': 10},
                             {'compound': 'MEDIUM', 'startLap': 11, 'endLap': 13}]


def test_no_live_data_gives_no_prediction(monkeypatch, sent):
    answers(monkeypatch, get_lap_data=[])
    monkeypatch.setattr(signalr_service, 'cache', signalr_service.LiveTimingCache())
    assert asyncio.run(model_service.predict_for_driver(1, 4)) is None
