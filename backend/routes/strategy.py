"""
backend/routes/strategy.py
ML strategy predictions and SHAP explanations.
"""
from fastapi import APIRouter, HTTPException, Depends
from typing import List, Optional
from backend.services.model_service import predict_for_driver
from backend.services import openf1_service as openf1
from backend.schemas import ShapValue
from backend.dependencies import require_auth

router = APIRouter()


@router.get('/predict/{driver_number}')
async def predict_strategy(driver_number: int, session_key: Optional[str] = None,
                            user=Depends(require_auth)):
    """ML pit-stop prediction for a driver in the current session."""
    if not session_key:
        try:
            session_key = await openf1.get_latest_session_key()
        except Exception:
            pass
    # Fall back to SignalR session key if OpenF1 is blocked
    if not session_key:
        try:
            from backend.services.signalr_service import cache
            si = cache.get('SessionInfo') or {}
            session_key = si.get('Key')
        except Exception:
            pass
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


@router.get('/predict-all')
async def predict_all_drivers(session_key: Optional[str] = None, user=Depends(require_auth)):
    """Predictions for all drivers in the current session."""
    if not session_key:
        try:
            session_key = await openf1.get_latest_session_key()
        except Exception:
            pass
    if not session_key:
        try:
            from backend.services.signalr_service import cache
            si = cache.get('SessionInfo') or {}
            session_key = si.get('Key')
        except Exception:
            pass
    if not session_key:
        raise HTTPException(status_code=404, detail='No active session')

    drivers = await openf1.get_drivers(session_key)
    if not drivers:
        try:
            from backend.services.signalr_service import cache
            dl = cache.get('DriverList') or {}
            drivers = []
            for num_str, drv in dl.items():
                if isinstance(drv, dict):
                    drivers.append({
                        'driver_number': int(num_str) if num_str.isdigit() else 0,
                        'name_acronym': drv.get('Tla', '???')
                    })
        except Exception:
            pass

    results = []
    for drv in drivers:
        dn = drv.get('driver_number')
        if dn:
            result = await predict_for_driver(session_key, dn)
            if result:
                result['driver_code'] = drv.get('name_acronym', '???')
                results.append(result)
    return results
