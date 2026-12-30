"""
backend/routes/historical.py
Historical race data via FastF1.
"""
import asyncio
import logging
from fastapi import APIRouter, HTTPException, Depends, Request
from typing import Optional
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


@router.get('/laps')
async def get_laps(request: Request, year: int, round: int, driver: Optional[str] = None,
                   user=Depends(require_auth)):
    if agent_enabled():
        return await proxy_request(request)
    loop = asyncio.get_event_loop()
    data = await loop.run_in_executor(None, ff1.get_race_laps, year, round, driver)
    return data


@router.get('/results')
async def get_results(request: Request, year: int, round: int, user=Depends(require_auth)):
    data = await _from_open_source(openf1_history.get_results, year, round)
    return data or await _agent_or_fastf1(request, ff1.get_session_results, year, round) or []


@router.get('/circuit-history/{circuit_id}')
async def get_circuit_history(request: Request, circuit_id: str, user=Depends(require_auth)):
    if agent_enabled():
        return await proxy_request(request)
    loop = asyncio.get_event_loop()
    data = await loop.run_in_executor(None, ff1.get_circuit_history, circuit_id)
    return data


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
bio_cache = {}

@router.get('/driver-bio/{driver_id}')
async def get_driver_bio(driver_id: str, name: str = "", user=Depends(require_auth)):
    if driver_id in bio_cache:
        return bio_cache[driver_id]

    # Generate an AI bio for the driver using Gemini (cached so it doesn't spam)
    from backend.config import get_settings
    settings = get_settings()
    api_key = settings.GEMINI_API_KEY
    if not api_key:
        fallback = {"bio": f"{name} is a Formula 1 driver. (Gemini API key missing)", "legacy_score": 75}
        bio_cache[driver_id] = fallback
        return fallback
        
    try:
        from google import genai
        client = genai.Client(api_key=api_key)
        
        prompt = (
            f"Write a 3-sentence career summary for Formula 1 driver {name} (ID: {driver_id}). "
            "Focus on their most significant achievements, driving style, or era they raced in. "
            "Also, output a 'legacy_score' from 1 to 100 based on their historical F1 impact (e.g. Schumacher/Hamilton = 99, 1-race rookies = 20). "
            "Return EXACTLY this JSON format and nothing else: {\"bio\": \"...\", \"legacy_score\": 85}"
        )
        response = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=prompt,
        )
        import re, json
        raw = response.text.strip()
        raw = re.sub(r'^```(?:json)?\s*', '', raw)
        raw = re.sub(r'\s*```$', '', raw).strip()
        
        match = re.search(r'\{.+\}', raw, re.DOTALL)
        if match:
            raw = match.group(0)
            
        data = json.loads(raw)
        result = {"bio": data.get("bio", "Bio unavailable."), "legacy_score": data.get("legacy_score", 50)}
        bio_cache[driver_id] = result
        return result
    except Exception as e:
        error_result = {"bio": f"{name} is a Formula 1 driver. Detailed AI biography is currently delayed due to F1 data link limits (API quota).", "legacy_score": 70}
        return error_result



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
