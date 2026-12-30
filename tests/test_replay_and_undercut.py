"""Race Replay files and the undercut model."""
import json
from pathlib import Path

import pandas as pd
import pytest

from ml import replay, undercut
from ml.features import race_distance

REPLAYS = Path('frontend/public/data/replays')
METRICS = Path('ml/models/metrics.json')


def test_frames_show_lapped_and_retired_cars():
    ends = {1: {l: 90.0 * l for l in range(1, 11)},            # leader
            2: {l: 90.0 * l + 2 for l in range(1, 11)},
            3: {l: 100.0 * l for l in range(1, 10)},            # one lap down at the end
            4: {l: 90.0 * l + 1 for l in range(1, 4)}}          # retires after lap 3
    order = replay.frames(ends, 10)
    assert [row[0] for row in order[1]] == [1, 4, 2, 3]
    assert order[1][2] == [2, 2, 2.0, 0, 0]
    last = {row[0]: row for row in order[9]}
    assert last[3][1:] == [9, None, 1, 0]
    assert last[4][1:] == [3, None, 7, 1] and order[9][-1][0] == 4


def test_cool_down_lap_is_not_part_of_the_race():
    laps = [{'driver_number': d, 'lap_number': n, 'lap_duration': 100.0} for d in range(1, 6) for n in range(1, 45)]
    assert race_distance(laps + [{'driver_number': 1, 'lap_number': 45, 'lap_duration': 130.0}]) == 44


def test_judge():
    stints = {1: [{'compound': 'SOFT', 'start': 1, 'end': 12}, {'compound': 'HARD', 'start': 13, 'end': 30}]}
    table = pd.DataFrame([{'driver_number': 1, 'lap': lap, 'pit': lap in (11, 20), 'tyre': 'HARD', 'stop_lap': 14}
                          for lap in range(1, 31) if lap != 12])
    stops, summary = replay.judge(stints, table)
    assert stops[0]['made_on'] == 7 and stops[0]['lap_ok'] and stops[0]['tyre_ok']
    assert (summary['stops'], summary['alarms'], summary['alarms_ok']) == (1, 2, 1)


def test_published_replays_were_never_trained_on():
    test_races = json.loads(METRICS.read_text(encoding='utf-8'))['data']['test_races']
    index = json.loads((REPLAYS / 'index.json').read_text(encoding='utf-8'))
    assert len(index) == len(test_races) > 0
    for race in index:
        assert any(r.startswith(f"{race['season']}_{race['round']:02d}_") for r in test_races)
        data = json.loads((REPLAYS / race['file']).read_text(encoding='utf-8'))
        assert len(data['frames']) == data['total_laps'] and data['predictions']


def test_undercut_attempts():
    def car(number, offset, stop, slow=0):
        laps = []
        for lap in range(1, 21):
            laps.append({'driver_number': number, 'lap_number': lap, 'lap_duration': 90.0,
                         'date_start': pd.Timestamp('2026-01-01T12:00:00Z').isoformat() if lap == 1 else None})
        start = pd.Timestamp('2026-01-01T12:00:00Z') + pd.Timedelta(seconds=offset)
        for lap in laps:
            lost = slow if lap['lap_number'] > stop else 0
            lap['date_start'] = (start + pd.Timedelta(seconds=90 * (lap['lap_number'] - 1) + lost)).isoformat()
        stints = [{'driver_number': number, 'stint_number': 1, 'lap_start': 1, 'lap_end': stop, 'compound': 'SOFT', 'tyre_age_at_start': 0},
                  {'driver_number': number, 'stint_number': 2, 'lap_start': stop + 1, 'lap_end': 20, 'compound': 'HARD', 'tyre_age_at_start': 0}]
        return laps, stints
    (a_laps, a_stints), (d_laps, d_stints) = car(1, 2, 10, slow=20), car(2, 0, 12, slow=23)
    raw = {'laps': a_laps + d_laps, 'stints': a_stints + d_stints, 'race_control': []}
    [attempt] = undercut.find_attempts(raw)
    assert attempt == {'gap': 2.0, 'response': 2, 'defender_age': 10, 'attacker_age': 10, 'margin': pytest.approx(1.0)}


def test_undercut_model_makes_sense_and_beats_the_baseline():
    model = json.loads(Path(undercut.OUTPUT).read_text(encoding='utf-8'))
    c = model['coefficients']
    assert c['gap'] < 0 < c['defender_age'] and c['response'] > 0 and model['chance_slope'] > 0
    assert model['test']['brier'] < model['test']['baseline_brier']
