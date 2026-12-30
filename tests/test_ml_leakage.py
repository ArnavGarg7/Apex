"""Guards against data leakage in the pit-stop models. Run: python -m pytest tests"""
import copy
import math

import numpy as np
import pandas as pd
import pytest

from ml import predict, train
from ml.features import (COMPOUND_DECODE, FEATURES, ID_COLUMNS, RACE_CONTEXT, TARGETS, TYRE_CONTEXT, circuit_key,
                         engineer_features, is_safety_car, lap_time_deltas, race_context)
from ml.split import split_by_race


def driver_race(compounds=('SOFT', 'HARD'), stint_len=10, retire=False):
    """Raw FastF1-style laps for one driver, stopping every `stint_len` laps."""
    rows = []
    for s, compound in enumerate(compounds, 1):
        for i in range(1, stint_len + 1):
            stops = i == stint_len and (s < len(compounds) or retire)
            rows.append({'LapNumber': float((s - 1) * stint_len + i), 'Compound': compound,
                         'TyreLife': float(i), 'LapTime': pd.Timedelta(seconds=90 + i * 0.1),
                         'TrackStatus': '1', 'Stint': float(s),
                         'PitInTime': pd.Timedelta(hours=1) if stops else pd.NaT})
    return pd.DataFrame(rows)


def dataset(seasons=(2024, 2025), rounds=10):
    rng, frames = np.random.default_rng(0), []
    for season in seasons:
        for rnd in range(1, rounds + 1):
            for driver in ('AAA', 'BBB', 'CCC'):
                tyres = rng.choice(['SOFT', 'MEDIUM', 'HARD'], size=3)
                f = engineer_features(driver_race(tyres, int(rng.integers(8, 15))), f'track_{rnd}', 60)
                f['season'], f['round'], f['driver'] = season, rnd, driver
                f['race'] = f'{season}_{rnd:02d}'
                f[RACE_CONTEXT] = rng.uniform(0, 20, (len(f), len(RACE_CONTEXT)))
                f[TYRE_CONTEXT] = rng.uniform(0, 3, (len(f), len(TYRE_CONTEXT)))
                frames.append(f)
    return pd.concat(frames, ignore_index=True)


# --- Targets must not be features ---------------------------------------------

@pytest.mark.parametrize('model', FEATURES)
def test_no_target_or_identifier_is_a_feature(model):
    assert not set(FEATURES[model]) & set(TARGETS.values())
    assert not set(FEATURES[model]) & set(ID_COLUMNS)


@pytest.mark.parametrize('model', FEATURES)
def test_no_feature_is_a_copy_of_the_target(model):
    """Catches the target sneaking in under another column name."""
    rows = train.rows_for(model, dataset()).assign(circuit_id_enc=0.0)
    for feature in FEATURES[model]:
        assert not np.allclose(rows[feature].astype(float), rows[TARGETS[model]].astype(float), equal_nan=True), feature


def test_training_refuses_a_leaky_feature_list(monkeypatch):
    leaky = copy.deepcopy(FEATURES)
    leaky['compound'].append(TARGETS['compound'])
    monkeypatch.setattr(train, 'FEATURES', leaky)
    with pytest.raises(ValueError, match='forbidden'):
        train.check_no_leakage(split_by_race(dataset()))


# --- A race belongs to exactly one split --------------------------------------

@pytest.mark.parametrize('seasons', [(2024,), (2023, 2024), (2022, 2023, 2024)])
def test_no_race_in_two_splits(seasons):
    df = dataset(seasons)
    parts = split_by_race(df)
    races = [set(p['race']) for p in parts.values()]
    assert all(races)
    assert sum(map(len, races)) == len(set.union(*races)) == df['race'].nunique()
    if len(seasons) > 1:
        assert set(parts['test']['season']) == {max(seasons)}


def test_training_refuses_overlapping_races():
    parts = split_by_race(dataset())
    parts['val'] = pd.concat([parts['val'], parts['train'].head(1)])
    with pytest.raises(ValueError, match='both train and val'):
        train.check_no_leakage(parts)


# --- Features only look backwards ---------------------------------------------

def test_future_laps_do_not_change_features():
    laps = driver_race(('SOFT', 'MEDIUM', 'HARD'))
    laps.loc[7, 'LapTime'] = pd.Timedelta(seconds=80)  # a fast lap later in stint 1
    whole = engineer_features(laps, 'x', 60)
    so_far = engineer_features(laps.iloc[:5], 'x', 60)
    columns = [c for c in FEATURES['pit'] if c != 'circuit_id_enc' and c not in RACE_CONTEXT]
    pd.testing.assert_frame_equal(whole[columns].iloc[:5], so_far[columns])


def test_race_context_ignores_anything_after_the_line_crossing():
    ends = {car: {lap: 90 * lap + offset for lap in range(1, 21)} for car, offset in ((1, 0), (2, 3), (3, 5))}
    stops = {1: [9], 3: [10]}
    seen = race_context(ends, stops, 2, 10)
    # Car 1 stopped on lap 9. Car 3 stops on lap 10, but reaches the pits after us: not known yet.
    assert seen == {'gap_ahead': 3, 'gap_behind': 2, 'rivals_pitted': 1, 'cars_pitted': 1}
    now = ends[2][10]
    known = {car: {lap: at for lap, at in laps.items() if at <= now} for car, laps in ends.items()}
    assert race_context(known, stops, 2, 10) == seen
    assert race_context(ends, stops, 1, 10)['gap_ahead'] is None  # leader


def test_lap_time_delta():
    result = lap_time_deltas([91.0, 90.0, 120.0, 90.5, None], [False, False, True, False, False])
    assert result[:4] == [0.0, 0.0, 30.0, 0.5] and math.isnan(result[4])


# --- Labels -------------------------------------------------------------------

def test_labels():
    f = engineer_features(driver_race(('SOFT', 'HARD')), 'x', 60).set_index('lap_number')
    assert 10 not in f.index  # the in-lap
    assert f.loc[1, 'laps_to_stop'] == 9 and f.loc[9, 'laps_to_stop'] == 1
    assert f['pitted_next_lap'].sum() == 1 and f.loc[9, 'pitted_next_lap'] == 1
    assert COMPOUND_DECODE[f.loc[9, 'next_compound_enc']] == 'HARD'
    assert f.loc[11:, ['laps_to_stop', 'next_compound_enc']].isna().all().all()


def test_retirement_is_not_a_stop():
    f = engineer_features(driver_race(('SOFT',), retire=True), 'x', 60)
    assert f['pitted_next_lap'].sum() == 0 and f['laps_to_stop'].isna().all()


def test_helpers():
    assert is_safety_car('24') and not is_safety_car('12')
    assert circuit_key('Spanish Grand Prix', 2025) == circuit_key('Barcelona Grand Prix', 2026) == 'barcelona'
    assert circuit_key('Spanish Grand Prix', 2026) == 'madrid'
    assert circuit_key('Bahrain Grand Prix', 2026) == 'sepang' != circuit_key('Bahrain Grand Prix', 2027)


# --- Train, save, load, predict -----------------------------------------------

def test_train_then_predict(tmp_path, monkeypatch):
    monkeypatch.setattr(train, 'MODEL_DIR', str(tmp_path))
    monkeypatch.setattr(train, 'README', str(tmp_path / 'none.md'))
    monkeypatch.setattr(predict, 'MODEL_DIR', str(tmp_path))
    monkeypatch.setattr(predict, '_models', {})
    csv = tmp_path / 'data.csv'
    dataset().to_csv(csv, index=False)
    train.main(str(csv))
    assert (tmp_path / 'metrics.json').exists()

    row = {'lap_number': 58, 'tyre_age': 9, 'compound_enc': 0, 'lap_time_delta': None,
           'sc_lap': 0, 'circuit_id': 'never_seen', 'total_race_laps': 60, 'pit_loss_avg': 22.0}
    out = predict.predict_pit(row)
    assert set(out) == {'should_pit', 'pit_confidence', 'recommended_compound',
                        'compound_probabilities', 'optimal_pit_lap', 'shap_values'}
    assert 58 < out['optimal_pit_lap'] <= 60
    assert predict.predict_pit({**row, 'lap_number': 60})['optimal_pit_lap'] == 60
    assert set(out['compound_probabilities']) == set(COMPOUND_DECODE.values())
    assert set(out['shap_values']) == set(FEATURES['pit'])
