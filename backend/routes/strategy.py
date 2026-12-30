"""
backend/routes/strategy.py
ML strategy predictions and SHAP explanations.
"""
from fastapi import APIRouter, HTTPException, Depends
from typing import Optional
from backend.services.model_service import live_board, predict_for_driver
from backend.services import openf1_service as openf1
from backend.schemas import ShapValue
from backend.dependencies import require_auth

router = APIRouter()


async def _current_session_key():
    """The live relay's session first: OpenF1's "latest" can be an older session."""
    from backend.services.signalr_service import cache
    live_key = (cache.get('SessionInfo') or {}).get('Key') if cache.is_populated else None
    if live_key:
        return live_key
    try:
        return await openf1.get_latest_session_key()
    except Exception:
        return None


@router.get('/predict/{driver_number}')
async def predict_strategy(driver_number: int, session_key: Optional[str] = None,
                            user=Depends(require_auth)):
    """ML pit-stop prediction for a driver in the current session."""
    session_key = session_key or await _current_session_key()
    if not session_key:
        raise HTTPException(status_code=404, detail='No active session')

    result = await predict_for_driver(session_key, driver_number)
    if not result:
        raise HTTPException(status_code=422, detail='Could not generate prediction')

    # Shape SHAP values
    shap_list = [
        ShapValue(
            feature=k,
            value=v,
            direction='pit' if v > 0 else 'stay',
        )
        for k, v in result.get('shap_values', {}).items()
    ]
    shap_list.sort(key=lambda x: abs(x.value), reverse=True)

    return {
        'driver_number': driver_number,
        'should_pit': result.get('should_pit', False),
        'pit_confidence': result.get('pit_confidence', 0.0),
        'recommended_compound': result.get('recommended_compound', 'UNKNOWN'),
        'compound_probabilities': result.get('compound_probabilities', {}),
        'optimal_pit_lap': result.get('optimal_pit_lap', 0),
        'shap_values': [s.dict() for s in shap_list],
        'actual_stints': result.get('stints', []),
        'total_laps': result.get('total_laps', 60),
        'data_delay_seconds': 30,
    }


@router.get('/board')
async def pit_board(user=Depends(require_auth)):
    """Every running car: chance of a stop next lap, expected lap and next tyre. Empty when no race is live."""
    return await live_board()
