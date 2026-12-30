"""Tyre information from the weekend, real pit chances, and the automatic replay update."""
import json

import numpy as np
import pytest

from ml import predict, replay
from ml.features import tyre_context, weekend_summary
from scripts import update_replays

RACE, PRACTICE, QUALIFYING = 30, 10, 20


def practice(driver, soft, hard):
    """A six-lap run on softs, then one on hards."""
    stints = [{'session_key': PRACTICE, 'driver_number': driver, 'compound': c, 'tyre_age_at_start': 0,
               'lap_start': a, 'lap_end': a + 5} for c, a in (('SOFT', 1), ('HARD', 7))]
    laps = [{'session_key': PRACTICE, 'driver_number': driver, 'lap_number': n,
             'lap_duration': soft if n < 7 else hard} for n in range(1, 13)]
    return stints, laps


def test_weekend_summary():
    stints, laps = [], []
    for driver in (1, 2, 3):
        s, l = practice(driver, 90.0, 91.0)
        stints += s
        laps += l
    race = {'session_key': RACE, 'driver_number': 1, 'compound': 'MEDIUM', 'tyre_age_at_start': 0}
    used = {'session_key': QUALIFYING, 'driver_number': 1, 'compound': 'SOFT', 'tyre_age_at_start': 2}
    out = weekend_summary([*stints, race, used], laps, RACE, {PRACTICE}, sprint=False)
    assert out['new_sets']['1'] == [1, 0, 1]     # neither the race nor used sets count
    assert out['pace'] == [-0.5, None, 0.5]      # nobody tried the medium


def test_tyre_context_never_looks_ahead():
    weekend = {'sprint': False, 'new_sets': {'1': [6, 1, 0]}, 'pace': [-0.5, None, 0.5]}
    ends = {1: {n: n * 90.0 for n in range(1, 40)}, 2: {n: n * 90.0 + 5 for n in range(1, 40)}}
    stints = {1: [{'compound': 'MEDIUM', 'start': 1, 'age': 0}, {'compound': 'HARD', 'start': 20, 'age': 0}],
              2: [{'compound': 'MEDIUM', 'start': 1, 'age': 0}, {'compound': 'HARD', 'start': 11, 'age': 0}]}
    before = tyre_context(ends, stints, weekend, 1, 10, 50)
    after = tyre_context(ends, stints, weekend, 1, 11, 50)
    assert (before['new_soft'], before['new_medium'], before['new_hard'], before['laps_left']) == (2, 1, 2, 40)
    assert before['fitted_hard'] is None         # the rival is still in the pit lane
    assert after['fitted_hard'] == 1.0
    assert after['new_hard'] == 2                # our own stop on lap 19 is still in the future
    assert tyre_context(ends, stints, weekend, 1, 20, 50)['new_hard'] == 1
    assert tyre_context(ends, stints, None, 1, 10, 50)['new_soft'] is None


def test_chances_keep_the_order_of_the_scores():
    chances = predict.to_chance([0.0, 0.2, 0.5, 0.9, 1.0], (1.0, -3.0))
    assert np.all(np.diff(chances) > 0) and 0 < chances[0] and chances[-1] < 1


def test_update_adds_only_new_races(monkeypatch, tmp_path):
    monkeypatch.setattr(replay, 'OUT_DIR', str(tmp_path))
    monkeypatch.setattr(update_replays, 'RAW_DIR', str(tmp_path / 'raw'))
    monkeypatch.setattr(predict, '_models', {'meta': {'trained_seasons': [2024, 2025]}})
    old = {'file': '2026-01.json', 'season': 2026, 'round': 1}
    (tmp_path / 'index.json').write_text(json.dumps([old]))
    races = [{'session_key': n, 'season': 2026, 'round': n, 'name': f'Race {n}', 'date': '2026-01-01', 'weekend': []}
             for n in (1, 2, 3)]
    monkeypatch.setattr(update_replays, 'finished_races', lambda year: [dict(r) for r in races] if year == 2026 else [])
    asked = []

    def load(key, weekend):
        asked.append(key)
        return {'laps': [1], 'stints': [] if key == 3 else [1]}  # OpenF1 does not have race 3 yet
    monkeypatch.setattr(update_replays, 'load_race', load)
    monkeypatch.setattr(update_replays, 'build_race', lambda *a: None)
    monkeypatch.setattr(replay, 'build', lambda raw, info, rows: {**info, 'total_laps': 50, 'summary': {}})

    assert update_replays.main() == 1
    assert asked == [2, 3]                       # race 1 is not downloaded again
    index = json.loads((tmp_path / 'index.json').read_text())
    assert index[0] == old and [r['round'] for r in index] == [1, 2]


def test_no_replay_of_a_training_season(monkeypatch, tmp_path):
    monkeypatch.setattr(replay, 'OUT_DIR', str(tmp_path))
    monkeypatch.setattr(predict, '_models', {'meta': {'trained_seasons': [2025]}})
    with pytest.raises(ValueError):
        replay.publish([({}, {'season': 2025, 'round': 1, 'name': 'x'}, None)])
