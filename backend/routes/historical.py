"""
backend/routes/historical.py
Historical race data via FastF1.
"""
import asyncio
import logging
from fastapi import APIRouter, HTTPException, Depends, Request
from backend.services import fastf1_service as ff1
from backend.services import openf1_history
from backend.services.agent_proxy import agent_enabled, proxy_request
from backend.dependencies import require_auth

router = APIRouter()
logger = logging.getLogger(__name__)


async def _from_open_source(fn, *args):
    """Try OpenF1/Jolpica, which work from the cloud without the home PC agent."""
    try:
        return await asyncio.get_event_loop().run_in_executor(None, fn, *args)
    except Exception as e:
        logger.warning(f'{fn.__name__}{args} failed, falling back: {e}')
        return None


def _require_data(has_data, year: int):
    """Say why there is no data instead of returning an empty chart."""
    if has_data:
        return
    if year < openf1_history.FIRST_OPENF1_YEAR:
        detail = f'Lap data is available from {openf1_history.FIRST_OPENF1_YEAR} onwards.'
    else:
        detail = 'No lap data is available for this session yet. Please try again later.'
    raise HTTPException(status_code=503, detail=detail)


async def _agent_or_fastf1(request: Request, fn, *args):
    """Older seasons: home PC agent if configured, otherwise FastF1 in-process."""
    if agent_enabled():
        try:
            return await proxy_request(request)
        except HTTPException as e:
            logger.warning(f'Agent unavailable: {e.detail}')
            return None
    return await asyncio.get_event_loop().run_in_executor(None, fn, *args)


@router.get('/results')
async def get_results(request: Request, year: int, round: int, user=Depends(require_auth)):
    data = await _from_open_source(openf1_history.get_results, year, round)
    return data or await _agent_or_fastf1(request, ff1.get_session_results, year, round) or []


@router.get('/telemetry-compare')
async def get_telemetry_compare(request: Request, year: int, round: int, driver1: str, driver2: str, user=Depends(require_auth)):
    args = (year, round, driver1, driver2)
    data = await _from_open_source(openf1_history.get_telemetry_comparison, *args)
    data = data or await _agent_or_fastf1(request, ff1.get_telemetry_comparison, *args)
    _require_data(data and any(d.get('telemetry') for d in data.values()), year)
    return data


@router.get('/race-pace')
async def get_race_pace(request: Request, year: int, round: int, driver1: str, driver2: str, user=Depends(require_auth)):
    args = (year, round, driver1, driver2)
    data = await _from_open_source(openf1_history.get_race_pace_comparison, *args)
    data = data or await _agent_or_fastf1(request, ff1.get_race_pace_comparison, *args)
    _require_data(data and any(data.values()), year)
    return data


@router.get('/drivers')
async def get_drivers(user=Depends(require_auth)):
    loop = asyncio.get_event_loop()
    data = await loop.run_in_executor(None, ff1.get_all_drivers)
    return data


@router.get('/constructors')
async def get_constructors(user=Depends(require_auth)):
    loop = asyncio.get_event_loop()
    data = await loop.run_in_executor(None, ff1.get_all_constructors)
    return data


@router.get('/tyre-deg')
async def get_tyre_deg(request: Request, year: int, round: int, user=Depends(require_auth)):
    """
    FP2 long-run tyre degradation analysis. Returns per-compound deg rate (s/lap)
    and a 1-stop vs 2-stop prediction for the race weekend.
    """
    data = await _from_open_source(openf1_history.get_fp2_degradation, year, round)
    data = data or await _agent_or_fastf1(request, ff1.get_fp2_degradation, year, round)
    if data and data.get('degradation_s_per_lap'):
        return data
    if year < openf1_history.FIRST_OPENF1_YEAR:
        note = f'FP2 data is available from {openf1_history.FIRST_OPENF1_YEAR} onwards.'
    else:
        note = 'No FP2 long runs for this round (most sprint weekends have no FP2).'
    return {
        'degradation_s_per_lap': {},
        'predicted_strategy': 'Unknown',
        'note': note,
    }
