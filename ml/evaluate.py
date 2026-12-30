"""
ml/evaluate.py
Scores for the three models and for the simple baselines they have to beat.
Everything a baseline needs is learned from the training races only.
"""
import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score, brier_score_loss, f1_score, mean_absolute_error,
    precision_recall_curve, precision_score, recall_score,
)


def pit_scores(y_true, scores, threshold: float) -> dict:
    scores = np.asarray(scores, dtype=float)
    pred = scores >= threshold
    return {
        'precision': float(precision_score(y_true, pred, zero_division=0)),
        'recall':    float(recall_score(y_true, pred, zero_division=0)),
        'f1':        float(f1_score(y_true, pred, zero_division=0)),
        'pr_auc':    float(average_precision_score(y_true, scores)),
    }


def best_threshold(y_true, scores) -> float:
    """Threshold with the highest F1. Only ever call this on validation data."""
    precision, recall, thresholds = precision_recall_curve(y_true, scores)
    f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-12)
    return float(thresholds[np.argmax(f1[:-1])])


def calibration(y_true, chance) -> dict:
    """Do the percentages mean what they say? Groups laps by the chance they were given."""
    y_true, chance = np.asarray(y_true), np.asarray(chance, dtype=float)
    groups = []
    for low, high in ((0, .02), (.02, .05), (.05, .1), (.1, .2), (.2, 1.01)):
        inside = (chance >= low) & (chance < high)
        if inside.any():
            groups.append({'said': round(float(chance[inside].mean()), 3),
                           'happened': round(float(y_true[inside].mean()), 3), 'laps': int(inside.sum())})
    average = np.full(len(y_true), y_true.mean())
    return {'brier': float(brier_score_loss(y_true, chance)),
            'brier_always_average': float(brier_score_loss(y_true, average)), 'groups': groups}


def pit_baselines(val: pd.DataFrame, test: pd.DataFrame, target: str) -> dict:
    age_limit = best_threshold(val[target], val['tyre_age'])
    return {
        'never_pit':  pit_scores(test[target], np.zeros(len(test)), 0.5),
        'pit_at_tyre_age': {**pit_scores(test[target], test['tyre_age'], age_limit),
                            'tyre_age': age_limit},
    }


def compound_scores(y_true, y_pred) -> dict:
    return {
        'macro_f1': float(f1_score(y_true, y_pred, average='macro', zero_division=0)),
        'accuracy': float(np.mean(np.asarray(y_true) == np.asarray(y_pred))),
    }


def compound_baselines(train: pd.DataFrame, test: pd.DataFrame, target: str) -> dict:
    overall = train[target].mode().iloc[0]
    per_tyre = train.groupby('compound_enc')[target].agg(lambda s: s.mode().iloc[0])
    return {
        'most_common_next_tyre': compound_scores(test[target], np.full(len(test), overall)),
        'most_common_after_current_tyre': compound_scores(
            test[target], test['compound_enc'].map(per_tyre).fillna(overall)),
    }


def window_scores(y_true, y_pred) -> dict:
    return {'mae_laps': float(mean_absolute_error(y_true, y_pred))}


def window_baselines(train: pd.DataFrame, test: pd.DataFrame, target: str) -> dict:
    # Average tyre age at which each compound was changed, minus the current age
    stop_age = (train['tyre_age'] + train[target]).groupby(train['compound_enc']).mean()
    typical = test['compound_enc'].map(stop_age).fillna(stop_age.mean()) - test['tyre_age']
    return {
        'average_laps_to_stop': window_scores(test[target], np.full(len(test), train[target].mean())),
        'average_stint_length': window_scores(test[target], typical.clip(lower=1)),
    }
