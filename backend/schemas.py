"""
backend/schemas.py
Pydantic models for request/response validation.
"""
from pydantic import BaseModel
from typing import Optional, List, Dict


class ShapValue(BaseModel):
    feature:   str
    value:     float
    direction: str  # 'pit' | 'stay'


class StrategyPrediction(BaseModel):
    driver_number:         int
    should_pit:            bool
    pit_confidence:        float
    recommended_compound:  str
    compound_probabilities: Dict[str, float]
    optimal_pit_lap:       int
    shap_values:           List[ShapValue]
