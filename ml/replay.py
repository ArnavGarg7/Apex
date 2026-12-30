"""
ml/replay.py
Race Replay files: every lap of a race, plus what the models predicted at the time.

Predictions use only what was known at the end of that lap (ml/features.py), and
only races from the test season are published, which the models never trained on.
The site loads the files directly, so replays need no login, backend or live race.

Usage (after ml.train):  python -m ml.replay
"""
import json
import os

import numpy as np
import pandas as pd
import xgboost as xgb

from ml import predict
from ml.features import COMPOUND_DECODE, FEATURES, openf1_race_history, openf1_stints, race_distance, safety_car_laps

RAW_DIR = './data/openf1'
DATA = './data/processed/training_data.csv'
OUT_DIR = './frontend/public/data/replays'
LOOK_AHEAD = 5  # judge the forecast made this many laps before each real stop
CLOSE_LAPS = 3  # a forecast within this many laps counts as right


def forecasts(rows: pd.DataFrame) -> pd.DataFrame:
    """All three models on every lap of a race, using the same logic as predict_pit()."""
    predict._load_models()
    models = predict._models
    meta = models['meta']
    rows = rows.assign(circuit_id_enc=rows['circuit_id'].map(meta['circuits']).astype(float))
    pit_rows = rows[FEATURES['pit']].astype(float)
    score = models['pit'].predict_proba(pit_rows)[:, 1]
    tyre = np.array(meta['compound_classes'])[
        models['compound'].predict_proba(rows[FEATURES['compound']].astype(float)).argmax(axis=1)]
    laps_left = np.maximum(np.round(models['window'].predict(rows[FEATURES['window']].astype(float))), 1)
    shap = models['pit'].get_booster().predict(xgb.DMatrix(pit_rows), pred_contribs=True)[:, :-1]
    return pd.DataFrame({
        'driver_number': rows['driver_number'].to_numpy(),
        'lap': rows['lap_number'].to_numpy(),
        'score': predict.to_chance(score, meta['pit_scale']),
        'pit': predict.to_chance(score, meta['pit_scale']) >= meta['pit_threshold'],
        'tyre': [COMPOUND_DECODE[c] for c in tyre],
        'stop_lap': np.minimum(rows['lap_number'] + laps_left, rows['total_race_laps']).astype(int).to_numpy(),
        'shap': list(np.round(shap.astype(float), 2).tolist()),
    })


def frames(ends: dict, total: int) -> list:
    """
    The order of the race each time the leader completes a lap:
    [driver number, laps completed, seconds behind (None if lapped or out), laps down, out]
    """
    leader = {}
    for laps in ends.values():
        for lap, at in laps.items():
            if lap >= 1:
                leader[lap] = min(at, leader.get(lap, at))
    leader_laps = np.array([leader[l] for l in sorted(leader)])
    final = {d: max(l for l in laps) for d, laps in ends.items()}

    result = []
    for lap in range(1, total + 1):
        until = leader.get(lap + 1, float('inf'))
        order = []
        for driver, laps in ends.items():
            done = max((l for l, at in laps.items() if 1 <= l <= lap and at < until), default=0)
            at = laps.get(done, float('inf'))
            # Laps the leader had already finished when this car last crossed the line
            down = max(int((leader_laps <= at).sum()) - done, 0) if done else 0
            out = done == final[driver] and lap - done > down
            order.append((out, -done, at, driver, done, down))
        order.sort(key=lambda o: o[:3])
        result.append([[d, done, round(at - leader[lap], 3) if done == lap else None, lap - done, int(out)]
                       for out, _, at, d, done, _ in order])
    return result


def judge(stints: dict, table: pd.DataFrame) -> tuple:
    """Compare the forecasts with what the teams did: (stops, summary)."""
    by_lap = {(r.driver_number, r.lap): r for r in table.itertuples()}
    stops, real = [], {}
    for driver, runs in stints.items():
        for run, following in zip(runs, runs[1:]):
            lap = run['end']
            real.setdefault(driver, []).append(lap)
            seen_from = max(lap - LOOK_AHEAD, run['start'])
            made = next((by_lap[driver, l] for l in range(seen_from, lap) if (driver, l) in by_lap), None)
            stops.append({
                'driver': driver, 'lap': lap, 'from': run['compound'], 'to': following['compound'],
                'made_on': made and int(made.lap), 'said_lap': made and int(made.stop_lap),
                'said_tyre': made and made.tyre,
                'lap_ok': bool(made and abs(made.stop_lap - lap) <= CLOSE_LAPS),
                'tyre_ok': bool(made and made.tyre == following['compound']),
            })
    alarms = table[table['pit']]
    good = sum(any(0 < s - r.lap <= CLOSE_LAPS for s in real.get(r.driver_number, [])) for r in alarms.itertuples())
    judged = [s for s in stops if s['made_on']]
    return stops, {
        'stops': len(judged), 'lap_ok': sum(s['lap_ok'] for s in judged), 'tyre_ok': sum(s['tyre_ok'] for s in judged),
        'alarms': len(alarms), 'alarms_ok': int(good), 'look_ahead': LOOK_AHEAD, 'close': CLOSE_LAPS,
    }


def build(raw: dict, info: dict, rows: pd.DataFrame) -> dict:
    total = race_distance(raw['laps'])
    raw = {**raw, 'laps': [l for l in raw['laps'] if l['lap_number'] <= total]}
    ends, _ = openf1_race_history(raw['laps'], raw['stints'])
    raced = {l['driver_number'] for l in raw['laps']}
    ends = {d: {l: t for l, t in laps.items() if l >= 1} for d, laps in ends.items() if d in raced}
    ends = {d: laps for d, laps in ends.items() if laps}

    stints = {d: runs for d, runs in openf1_stints(raw['stints']).items() if d in ends}

    table = forecasts(rows)
    stops, summary = judge(stints, table)
    predictions = {}
    for r in table.itertuples():
        predictions.setdefault(int(r.driver_number), {})[int(r.lap)] = \
            [round(r.score, 3), int(r.pit), r.tyre[0], r.stop_lap, r.shap]
    return {
        **{k: info[k] for k in ('season', 'round', 'name', 'date')},
        'total_laps': total,
        'drivers': {d['driver_number']: {'code': d.get('name_acronym'), 'name': d.get('full_name'),
                                         'team': d.get('team_name')}
                    for d in raw['drivers'] if d['driver_number'] in ends},
        'frames': frames(ends, total),
        'lap_times': {d: {l['lap_number']: l['lap_duration'] for l in raw['laps']
                          if l['driver_number'] == d and l.get('lap_duration')} for d in ends},
        'stints': stints,
        'safety_car': sorted(safety_car_laps(raw['race_control'], total)),
        'features': FEATURES['pit'],
        'predictions': predictions,
        'stops': stops,
        'summary': summary,
    }


def read_index() -> list:
    path = os.path.join(OUT_DIR, 'index.json')
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def publish(races: list, keep: list = ()) -> list:
    """
    Write a replay file for each (raw, info, rows) and update the list of replays.
    keep: entries of the current list that stay as they are.
    """
    predict._load_models()
    trained = predict._models['meta']['trained_seasons']
    os.makedirs(OUT_DIR, exist_ok=True)
    index = list(keep)
    for raw, info, rows in races:
        if info['season'] in trained:
            raise ValueError(f"{info['name']} {info['season']} was used for training: its replay would not be a fair test")
        replay = build(raw, info, rows)
        name = f"{info['season']}-{info['round']:02d}.json"
        with open(os.path.join(OUT_DIR, name), 'w', encoding='utf-8') as f:
            json.dump(replay, f, separators=(',', ':'), ensure_ascii=False)
        index.append({'file': name, **{k: replay[k] for k in ('season', 'round', 'name', 'date', 'total_laps', 'summary')}})
        print(f"{info['name']}: {replay['summary']}")
    index.sort(key=lambda r: (r['season'], r['round']))
    with open(os.path.join(OUT_DIR, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(index, f, indent=1, ensure_ascii=False)
    return index


def main():
    data = pd.read_csv(DATA)
    with open(os.path.join(predict.MODEL_DIR, 'metrics.json'), encoding='utf-8') as f:
        test_races = set(json.load(f)['data']['test_races'])
    races = []
    with open(os.path.join(RAW_DIR, 'index.json'), encoding='utf-8') as f:
        for info in json.load(f):
            if info['race'] in test_races:
                with open(os.path.join(RAW_DIR, f"{info['session_key']}.json"), encoding='utf-8') as raw:
                    races.append((json.load(raw), info, data[data['race'] == info['race']]))
    print(f'{len(publish(races))} replays saved to {OUT_DIR}')


if __name__ == '__main__':
    main()
