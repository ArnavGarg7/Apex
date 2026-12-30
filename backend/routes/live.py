"""
backend/routes/live.py
Live timing and session data.

Data priority:
  1. F1 SignalR cache (real-time, free, no delay)  ← during active sessions
  2. OpenF1 REST API (30-s delay, free off-session) ← fallback
  3. FastF1 calendar (session detection only)        ← last resort during blocked races
"""
import asyncio
import json
import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from backend.services import openf1_service as openf1
from backend.dependencies import require_auth

logger = logging.getLogger(__name__)
router = APIRouter()


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _get_cache():
    """Return the module-level SignalR cache (lazy import to avoid circular deps)."""
    from backend.services.signalr_service import cache
    return cache


# ─── Live Ingest (local relay → cache) ────────────────────────────────────────

@router.post('/ingest')
async def ingest_live_data(request: Request):
    """
    Webhook for the local F1 relay (f1_local_relay.py).

    Cloud Run's datacenter IP is 403-blocked by F1's live-timing stream, so a
    relay running on an unblocked residential IP connects to F1 and forwards
    raw frames here. Authenticated with a shared secret (header X-Ingest-Secret),
    NOT Firebase — this is a machine-to-machine push.

    Body shapes:
      {"type": "snapshot", "result": { <category>: <data>, ... }}   # initial dump
      {"type": "feed",     "args":   <raw feed message> }           # incremental
    """
    from backend.config import get_settings
    secret = get_settings().LIVE_INGEST_SECRET
    if not secret:
        raise HTTPException(status_code=503, detail='Ingest not configured')
    if request.headers.get('X-Ingest-Secret', '') != secret:
        raise HTTPException(status_code=403, detail='Invalid ingest secret')

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail='Invalid JSON body')

    from backend.services.signalr_service import service
    # Process frames OFF the event loop. With a single worker, doing the
    # synchronous parse/merge inline would block every other request (live
    # timing SSE, monte-carlo, radio) while a live session floods frames.
    loop = asyncio.get_event_loop()
    msg_type = body.get('type')
    if msg_type == 'snapshot':
        await loop.run_in_executor(None, service.ingest_snapshot, body.get('result', {}))
    elif msg_type == 'feed':
        await loop.run_in_executor(None, service.ingest_feed, body.get('args'))
    else:
        raise HTTPException(status_code=400, detail=f'Unknown ingest type: {msg_type}')

    return {'status': 'ok'}


# ─── Session ─────────────────────────────────────────────────────────────────

# Every open dashboard polls /session every 5 s, but OpenF1's free tier allows only
# ~30 requests a minute in total, so the upstream answer is shared between users.
_SESSION_TTL = 30
_session_cache = {'expires': 0.0, 'data': None}
_session_lock = asyncio.Lock()


@router.get('/session')
async def get_current_session(user=Depends(require_auth)):
    """Current session status. The live relay is never cached; OpenF1 is, for 30 s."""
    if _get_cache().is_populated:
        return await _load_current_session()
    async with _session_lock:
        if time.time() >= _session_cache['expires']:
            _session_cache['data'] = await _load_current_session()
            _session_cache['expires'] = time.time() + _SESSION_TTL
        return _session_cache['data']


async def _load_current_session() -> dict:
    """
    Current session status.
    Priority: SignalR cache → OpenF1 REST → FastF1 calendar fallback.
    """
    from datetime import datetime, timezone, timedelta

    cache = _get_cache()

    # ① SignalR cache: available whenever the stream is connected
    if cache.is_populated:
        from backend.services.signalr_service import build_session_response
        return build_session_response(cache)

    # ② OpenF1 REST API (works off-session only)
    try:
        sessions = await openf1.get_session_status()

        # OpenF1 returns a dict with 'detail' when blocking (live race paywall)
        if isinstance(sessions, dict) and 'detail' in sessions:
            # Stream blocked → signal live-restricted, use calendar for metadata
            return await _restricted_fallback(openf1_blocked=True)

        if not sessions:
            return {'status': 'Off-Season', 'is_live': False, 'data_delay_seconds': 30}

        s = sessions[-1]
        is_live = s.get('session_status', '') in ('Started',)

        # Treat sessions ended > 6 h ago as off-season
        date_str = s.get('date_end') or s.get('date_start') or ''
        if date_str:
            try:
                ended = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
                if (datetime.now(timezone.utc) - ended) > timedelta(hours=6) and not is_live:
                    return {
                        'status': 'Off-Season', 'is_live': False,
                        'data_delay_seconds': 30,
                        'country_name': None, 'session_name': None, 'circuit_short_name': None,
                    }
            except Exception:
                pass

        return {**s, 'is_live': is_live, 'data_delay_seconds': 30}

    except Exception as e:
        logger.error(f'OpenF1 session error: {e}')
        if '429' in str(e):
            return {
                'status': 'API Rate Limited', 'is_live': False,
                'data_restricted': True, 'data_delay_seconds': 30,
            }
        # ③ Last resort: FastF1 calendar fallback
        return await _restricted_fallback()


async def _restricted_fallback(openf1_blocked: bool = False) -> dict:
    """
    Use FastF1 schedule when OpenF1 is blocked during a live race.
    A plain OpenF1 error (timeout, outage) only counts as live if the schedule says
    a session is running now; otherwise the site showed "LIVE RACE" in the off-season.
    """
    from datetime import datetime, timezone
    from backend.services import fastf1_service as ff1

    try:
        loop = asyncio.get_event_loop()
        year = datetime.now(timezone.utc).year
        ev = await loop.run_in_executor(None, ff1.get_current_event_info, year)
        if not openf1_blocked and not ev.get('is_running'):
            return {
                'status': 'Off-Season', 'is_live': False,
                'data_restricted': False, 'data_delay_seconds': 30,
            }
        return {
            'status':             ev.get('session_name', 'Race'),
            'is_live':            True,
            'data_restricted':    True,
            'data_delay_seconds': 30,
            'country_name':       ev.get('country_name'),
            'session_name':       ev.get('session_name'),
            'circuit_short_name': ev.get('circuit_short_name'),
            'meeting_name':       ev.get('meeting_name'),
        }
    except Exception:
        return {
            'status': 'Off-Season', 'is_live': False,
            'data_restricted': False, 'data_delay_seconds': 30,
        }


# ─── Live Timing ──────────────────────────────────────────────────────────────

@router.get('/timing')
async def get_live_timing(session_key: Optional[str] = None, user=Depends(require_auth)):
    """
    Returns latest timing board data. If session_key is omitted or 'latest',
    we first check the SignalR cache. If not available/stale, fallback to OpenF1.
    """
    cache = _get_cache()

    # ① SignalR cache
    if cache.is_populated and cache.get('TimingData'):
        from backend.services.signalr_service import build_timing_response
        return build_timing_response(cache)

    # ② OpenF1 fallback
    try:
        if not session_key:
            session_key = await openf1.get_latest_session_key()
        if not session_key:
            raise HTTPException(status_code=404, detail='No active session')

        drivers   = await openf1.get_drivers(session_key)
        intervals = await openf1.get_intervals(session_key)
        laps_all  = await openf1.get_lap_data(session_key)
        pits      = await openf1.get_pit_data(session_key)

        pit_counts    = {}
        for p in pits:
            dn = p.get('driver_number', 0)
            pit_counts[dn] = pit_counts.get(dn, 0) + 1

        interval_map = {i.get('driver_number'): i for i in intervals}

        timing = []
        for drv in drivers:
            dn          = drv.get('driver_number', 0)
            iv          = interval_map.get(dn, {})
            driver_laps = [l for l in laps_all if l.get('driver_number') == dn]
            latest_lap  = driver_laps[-1] if driver_laps else {}

            timing.append({
                'driver_number':  dn,
                'driver_code':    drv.get('name_acronym', '???'),
                'driver_name':    drv.get('full_name', ''),
                'team_name':      drv.get('team_name', ''),
                'position':       iv.get('position', 0),
                'gap_to_leader':  iv.get('gap_to_leader'),
                'interval':       iv.get('interval'),
                'last_lap_time':  latest_lap.get('lap_duration'),
                'compound':       latest_lap.get('compound', 'UNKNOWN'),
                'tyre_age':       latest_lap.get('tyre_life_laps', 0),
                'pit_stops':      pit_counts.get(dn, 0),
                'drs_open':       False,
                'data_delay_seconds': 30,
            })

        timing.sort(key=lambda x: x.get('position') or 99)
        return timing

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


# ─── Driver Laps ─────────────────────────────────────────────────────────────

@router.get('/lap-chart')
async def get_lap_chart(session_key: Optional[str] = None, user=Depends(require_auth)):
    """Lap history for all drivers (from cache) for the Lap Chart."""
    cache = _get_cache()
    if cache.is_populated:
        result = {}
        driver_list = cache.get('DriverList') or {}
        timing_app = cache.get('TimingAppData') or {}
        app_lines = timing_app.get('Lines', {})

        for num_str, drv in driver_list.items():
            if not isinstance(drv, dict): continue
            code = drv.get('Tla')
            if not code: continue
            
            with cache._lock:
                # lap history populated by signalr_service
                laps = list(cache._lap_history.get(code, []))
            
            al = app_lines.get(num_str, {})
            stints = al.get('Stints', {})
            pit_laps = []
            if isinstance(stints, dict):
                 laps_sum = 0
                 stint_list = list(stints.values())
                 for s in stint_list[:-1]:
                     if isinstance(s, dict):
                         laps_sum += int(s.get('TotalLaps', 0))
                         if laps_sum > 0:
                             pit_laps.append(laps_sum)
            
            result[code] = {
                'laps': laps,
                'teamName': drv.get('TeamName', ''),
                'pitLaps': pit_laps
            }
        return result
    return {}


# ─── SSE Live Stream ──────────────────────────────────────────────────────────

@router.get('/stream')
async def live_stream(request: Request, token: str = ''):
    """
    Server-Sent Events endpoint — pushes SignalR updates to the frontend
    in real time.  Connect with EventSource in the browser.

    Query param: ?token=<firebase_id_token>
    EventSource cannot send Authorization headers, so we accept the token
    as a query parameter and verify it manually.
    """
    # Manual auth — EventSource can only send query params, not headers
    if not token:
        raise HTTPException(status_code=401, detail='Missing authentication token')
    from backend.services.firebase_service import verify_token
    decoded = await verify_token(token)
    if not decoded:
        raise HTTPException(status_code=403, detail='Invalid or expired token')
    cache = _get_cache()
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    cache.register_sse_queue(queue)

    async def event_generator():
        try:
            # ① Send the current snapshot immediately on connect
            from backend.services.signalr_service import (
                build_session_response, build_timing_response,
            )
            if cache.is_populated:
                snapshot = {
                    'session': build_session_response(cache),
                    'timing':  build_timing_response(cache),
                }
                yield f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n"

            # ② Stream live updates
            while not await request.is_disconnected():
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=25.0)
                    yield f"event: update\ndata: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    # Send a heartbeat comment to keep the connection alive
                    yield ': heartbeat\n\n'

        finally:
            cache.unregister_sse_queue(queue)

    return StreamingResponse(
        event_generator(),
        media_type='text/event-stream',
        headers={
            'Cache-Control':              'no-cache',
            'X-Accel-Buffering':          'no',   # Disable nginx buffering
            'Access-Control-Allow-Origin': '*',
        },
    )
