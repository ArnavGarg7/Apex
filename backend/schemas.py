"""
backend/schemas.py
Pydantic models for request/response validation.
"""
from pydantic import BaseModel


class ShapValue(BaseModel):
    feature:   str
    value:     float
    direction: str  # 'pit' | 'stay'
