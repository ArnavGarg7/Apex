"""
ml/undercut.py
Undercut model, fitted on every real undercut attempt since 2023.

An attempt: the attacker is up to 6 s behind the defender and stops first; the
defender answers 1-6 laps later, with no safety car in between. The outcome is
the gap between the two cars once both are back up to speed.

The result is a handful of numbers, saved to frontend/src/data/undercutModel.json.
The website does the arithmetic itself (frontend/src/utils/undercut.js), so the
simulator works in live races and in replays without calling the backend.

Usage:  python -m ml.undercut
"""
import json
import os

import numpy as np
import pandas as pd
from sklearn.linear_model import HuberRegressor, LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss

from ml.features import openf1_race_history, safety_car_laps

RAW_DIR = './data/openf1'
OUTPUT = './frontend/src/data/undercutModel.json'
MAX_GAP_S, MAX_RESPONSE_LAPS, SETTLE_LAPS = 6.0, 6, 2
DRY = {'SOFT', 'MEDIUM', 'HARD'}
# gap: seconds behind before the stop; response: laps until the defender stops;
# ages: laps on each car's tyres when the attacker stops
FEATURES = ['gap', 'response', 'defender_age', 'attacker_age']


def find_attempts(raw: dict) -> list:
    ends, stops = openf1_race_history(raw['laps'], raw['stints'])
    slow = safety_car_laps(raw['race_control'], max(l['lap_number'] for l in raw['laps']))
    stints = {}
    for s in raw['stints']:
        if s.get('lap_start') and s.get('lap_end'):
            stints.setdefault(s['driver_number'], []).append(s)

    def stint_at(driver, lap):
        return next((s for s in stints.get(driver, []) if s['lap_start'] <= lap <= s['lap_end']), None)

    def tyre(driver, lap):
        s = stint_at(driver, lap)
        return s and ((s.get('compound') or '').upper(), (s.get('tyre_age_at_start') or 0) + lap - s['lap_start'] + 1)

    found = []
    for attacker, attacker_stops in stops.items():
        for stop in attacker_stops:
            for defender, defender_stops in stops.items():
                answer = next((s for s in sorted(defender_stops) if s >= stop), None)
                if defender == attacker or answer is None or not 1 <= answer - stop <= MAX_RESPONSE_LAPS:
                    continue
                settled = answer + SETTLE_LAPS
                a, d = ends.get(attacker, {}), ends.get(defender, {})
                if not {stop - 1, settled} <= a.keys() & d.keys() or slow & set(range(stop - 1, settled + 1)):
                    continue
                if any(stop < s <= settled for s in attacker_stops):
                    continue  # the attacker stopped again
                tyres = tyre(attacker, stop), tyre(defender, stop), tyre(attacker, stop + 1), tyre(defender, answer + 1)
                gap = a[stop - 1] - d[stop - 1]
                if None in tyres or any(t[0] not in DRY for t in tyres) or not 0 < gap <= MAX_GAP_S:
                    continue
                found.append({'gap': gap, 'response': answer - stop, 'defender_age': tyres[1][1],
                              'attacker_age': tyres[0][1], 'margin': d[settled] - a[settled]})
    return found


def fit(train: pd.DataFrame) -> dict:
    # Huber: a botched stop should not bend the line for everyone else
    line = HuberRegressor(max_iter=1000).fit(train[FEATURES], train['margin'])
    chance = LogisticRegression(C=1e6).fit(line.predict(train[FEATURES]).reshape(-1, 1), train['margin'] > 0)
    return {
        'intercept': float(line.intercept_),
        'coefficients': dict(zip(FEATURES, map(float, line.coef_))),
        'chance_intercept': float(chance.intercept_[0]),
        'chance_slope': float(chance.coef_[0][0]),
        'max_gap_s': MAX_GAP_S,
        'max_response_laps': MAX_RESPONSE_LAPS,
    }


def predict(model: dict, rows: pd.DataFrame) -> tuple:
    """(margin in seconds, + = attacker ahead; chance the undercut works)"""
    margin = model['intercept'] + sum(rows[f] * c for f, c in model['coefficients'].items())
    return margin, 1 / (1 + np.exp(-(model['chance_intercept'] + model['chance_slope'] * margin)))


def main():
    with open(os.path.join(RAW_DIR, 'index.json'), encoding='utf-8') as f:
        index = json.load(f)
    rows = []
    for race in index:
        with open(os.path.join(RAW_DIR, f"{race['session_key']}.json"), encoding='utf-8') as f:
            rows += [{**a, 'season': race['season']} for a in find_attempts(json.load(f))]
    data = pd.DataFrame(rows)
    latest = data['season'].max()
    train, test = data[data['season'] < latest], data[data['season'] == latest]
    worked = test['margin'] > 0

    model = fit(train)
    margin, chance = predict(model, test)
    # Baseline: "it works when the gap is small", with the best cut-off on past seasons
    cuts = np.arange(0.25, MAX_GAP_S, 0.25)
    cut = max(cuts, key=lambda c: accuracy_score(train['margin'] > 0, train['gap'] < c))
    model['test'] = {
        'season': int(latest), 'attempts': len(test), 'trained_on': len(train),
        'success_rate': round(float(worked.mean()), 3),
        'accuracy': round(accuracy_score(worked, chance > 0.5), 3),
        'baseline_accuracy': round(accuracy_score(worked, test['gap'] < cut), 3),
        'brier': round(brier_score_loss(worked, chance), 3),
        'baseline_brier': round(brier_score_loss(worked, np.full(len(test), (train['margin'] > 0).mean())), 3),
        'median_error_s': round(float((margin - test['margin']).abs().median()), 2),
    }
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, 'w', encoding='utf-8') as f:
        json.dump(model, f, indent=2)
    print(json.dumps(model, indent=2))
    return data


if __name__ == '__main__':
    main()
