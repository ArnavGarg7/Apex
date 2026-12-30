"""
ml/predict.py
Loads trained XGBoost models and provides inference functions.
"""
import logging
import math
import os
import pickle
import numpy as np
import pandas as pd
from ml.features import COMPOUND_DECODE, FEATURES
from ml.shap_explain import explain_prediction

logger = logging.getLogger(__name__)

MODEL_DIR = os.getenv('MODEL_DIR', './ml/models')

DEFAULT_RACE_LAPS = 57
_FILES = {'pit': 'pit_classifier', 'compound': 'compound_classifier',
          'window': 'window_regressor', 'meta': 'metadata'}
_models = {}


def _load_models():
    global _models
    if _models:
        return
    try:
        loaded = {}
        for key, name in _FILES.items():
            with open(os.path.join(MODEL_DIR, f'{name}.pkl'), 'rb') as f:
                loaded[key] = pickle.load(f)
    except FileNotFoundError as e:
        logger.warning(f"Model file not found: {e}. Run ml/train.py first.")
        return
    if loaded['meta']['features'] != FEATURES:
        logger.error('Saved models use different features from ml/features.py. Run ml/train.py again.')
        return
    _models = loaded
    logger.info("All ML models loaded successfully")


def to_chance(raw_scores, scale):
    """Raw classifier scores -> the real chance of a stop on the next lap."""
    raw = np.clip(np.asarray(raw_scores, dtype=float), 1e-6, 1 - 1e-6)
    slope, intercept = scale
    return 1 / (1 + np.exp(-(slope * np.log(raw / (1 - raw)) + intercept)))


def models_loaded() -> bool:
    _load_models()
    return bool(_models)


def race_laps(circuit_id: str) -> int:
    """Usual race distance at a circuit, for when the live feed does not say."""
    _load_models()
    return _models['meta']['race_laps'].get(circuit_id, DEFAULT_RACE_LAPS) if _models else DEFAULT_RACE_LAPS


def predict_pit(feature_row: dict) -> dict:
    """
    Run all three models on a single feature row.

    Args:
        feature_row: the features listed in ml/features.py, with 'circuit_id'
                     (from features.circuit_key) instead of 'circuit_id_enc'.
                     Missing or None values are treated as unknown.

    Returns:
        dict with:
          - should_pit: bool
          - pit_confidence: float [0,1], the chance of stopping on the next lap
          - recommended_compound: str (SOFT/MEDIUM/HARD/INTERMEDIATE/WET)
          - compound_probabilities: dict[str, float]
          - optimal_pit_lap: int
          - shap_values: dict[feature_name, float]
    """
    _load_models()
    if not _models:
        return _fallback_response()
    meta = _models['meta']

    circuit_id = feature_row.get('circuit_id')
    total_laps = int(feature_row.get('total_race_laps') or race_laps(circuit_id))
    row = {**feature_row, 'total_race_laps': total_laps,
           'circuit_id_enc': meta['circuits'].get(circuit_id)}

    def inputs(model: str) -> pd.DataFrame:
        values = {c: row.get(c) for c in FEATURES[model]}
        return pd.DataFrame([{c: math.nan if v is None else float(v) for c, v in values.items()}])

    # Pit probability. The threshold was chosen on validation races.
    X_pit = inputs('pit')
    pit_prob = float(to_chance(_models['pit'].predict_proba(X_pit)[0][1], meta['pit_scale']))

    # Next compound. Compounds absent from training get probability 0.
    probs = dict(zip(meta['compound_classes'], _models['compound'].predict_proba(inputs('compound'))[0]))
    compound_probs = {name: float(probs.get(code, 0.0)) for code, name in COMPOUND_DECODE.items()}

    # Laps until the next stop -> lap number, never past the end of the race
    laps_to_stop = max(1, round(float(_models['window'].predict(inputs('window'))[0])))
    current_lap = int(row.get('lap_number') or 0)

    return {
        'should_pit': pit_prob >= meta['pit_threshold'],
        'pit_confidence': pit_prob,
        'recommended_compound': max(compound_probs, key=compound_probs.get),
        'compound_probabilities': compound_probs,
        'optimal_pit_lap': min(current_lap + laps_to_stop, total_laps),
        'shap_values': explain_prediction(_models['pit'], X_pit),
    }


def _fallback_response() -> dict:
    return {
        'should_pit': False,
        'pit_confidence': 0.0,
        'recommended_compound': 'UNKNOWN',
        'compound_probabilities': {},
        'optimal_pit_lap': 0,
        'shap_values': {},
        'error': 'Models not loaded. Run ml/train.py first.',
    }
