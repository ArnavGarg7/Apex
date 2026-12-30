"""
backend/routes/storyteller.py
AI Post-Race Story generation using Gemini, with file-based caching.
"""
import os
import json
import asyncio
import logging
import time
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, Query
from backend.config import get_settings
from backend.dependencies import require_auth

router = APIRouter()
logger = logging.getLogger(__name__)

STORY_CACHE_DIR = Path('/tmp/stories')
STORY_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _load_cached_story(year: int, round_num: int) -> dict | None:
    path = STORY_CACHE_DIR / f"{year}_{round_num}.json"
    if path.exists():
        try:
            story = json.loads(path.read_text(encoding='utf-8'))
            # A plain-text fallback is kept for an hour, then the AI is tried again
            if not story.get('ai_generated') and time.time() - path.stat().st_mtime > 3600:
                return None
            return story
        except Exception:
            return None
    return None


def _save_story(year: int, round_num: int, story: dict):
    path = STORY_CACHE_DIR / f"{year}_{round_num}.json"
    try:
        path.write_text(json.dumps(story, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception as e:
        logger.warning(f"Could not cache story {year}_{round_num}: {e}")


def _generate_story(year: int, round_num: int) -> dict:
    """Synchronous: fetch race data + call Gemini to produce narrative."""
    from backend.services import fastf1_service as ff1
    from backend.services import openf1_history

    # 1. Get structured race data
    race_data = None
    try:
        race_data = openf1_history.get_race_story_data(year, round_num)
    except Exception as e:
        logger.warning(f"Open race data failed, trying FastF1: {e}")
    race_data = race_data or ff1.get_race_story_data(year, round_num)
    if not race_data:
        return {"error": "No race data available for this round.", "story": None}

    event_name = race_data.get("event_name", f"Round {round_num}")
    winner = race_data.get("winner", "Unknown")
    winner_team = race_data.get("winner_team", "")
    fastest_lap_driver = race_data.get("fastest_lap_driver", "Unknown")
    sc_laps = race_data.get("sc_laps", [])
    dnf_list = race_data.get("dnfs", [])
    top5 = race_data.get("top5", [])
    total_laps = race_data.get("total_laps", 0)
    notable_overtakes = race_data.get("notable_overtakes", "")

    # 2. Build Gemini prompt
    prompt = f"""You are an elite Formula 1 race analyst. Write a dramatic and insightful 3-paragraph post-race narrative for the {year} {event_name}.

Race Facts:
- Winner: {winner} ({winner_team})
- Top 5 finishers: {', '.join(top5)}
- Fastest lap: {fastest_lap_driver}
- Safety car deployed on laps: {sc_laps if sc_laps else 'None'}
- DNFs / retirements: {', '.join(dnf_list) if dnf_list else 'None'}
- Total race laps: {total_laps}
- Notable position changes: {notable_overtakes if notable_overtakes else 'Standard race, no dramatic swings'}

Instructions:
- Paragraph 1: Set the scene — starting grid, any early drama in the first laps.
- Paragraph 2: Mid-race story — strategy battles, safety cars, key overtakes and pit windows.
- Paragraph 3: The conclusion — how the winner secured victory, final standings narrative, championship implications.
- Use vivid, energetic language appropriate for F1 commentary.
- Aim for ~200 words total. Do not use bullet points or headings — pure prose only.
"""

    # 3. Call Gemini via REST
    ai_generated = False
    try:
        import httpx
        api_key = get_settings().GEMINI_API_KEY
        if not api_key:
            raise ValueError("GEMINI_API_KEY not set")
            
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{get_settings().GEMINI_MODEL}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}]
        }
        
        with httpx.Client(timeout=30.0) as client:
            res = client.post(url, json=payload)
            res.raise_for_status()
            
            resp_data = res.json()
            story_text = resp_data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
            story_text = story_text.strip()
            if not story_text:
                raise ValueError("Gemini returned an empty story")
            ai_generated = True
            
    except Exception as e:
        logger.error(f"Gemini storyteller error: {e}")
        story_text = (
            f"The {year} {event_name} saw {winner} claim victory in a commanding drive. "
            f"The race featured {len(sc_laps)} safety car period(s) and {len(dnf_list)} retirement(s). "
            f"{fastest_lap_driver} set the fastest lap of the race. "
            f"Full AI narrative temporarily unavailable."
        )

    result = {
        "year": year,
        "round": round_num,
        "event_name": event_name,
        "winner": winner,
        "winner_team": winner_team,
        "story": story_text,
        "ai_generated": ai_generated,
        "top5": top5,
        "sc_laps": sc_laps,
        "dnfs": dnf_list,
        "fastest_lap_driver": fastest_lap_driver,
    }
    return result


_story_lock = asyncio.Lock()


async def _get_or_create_story(year: int, round_num: int) -> dict:
    """Cached story, or a new one. The lock stops duplicate Gemini calls."""
    async with _story_lock:
        cached = _load_cached_story(year, round_num)
        if cached:
            return {**cached, 'cached': True}
        result = await asyncio.get_event_loop().run_in_executor(None, _generate_story, year, round_num)
        if result.get('story') and 'error' not in result:
            _save_story(year, round_num, result)
        return result


@router.get('/race')
async def get_race_story(year: int = Query(2025), round: int = Query(1), user=Depends(require_auth)):
    """AI-generated 3-paragraph race narrative for the given round, cached on disk."""
    return await _get_or_create_story(year, round)


@router.get('/latest')
async def get_latest_story(year: Optional[int] = Query(None), user=Depends(require_auth)):
    """
    Story of the most recent finished race (Dashboard widget). Generated on demand:
    Cloud Run wipes the disk cache whenever it scales to zero, so a cache-only
    lookup would almost always come back empty.
    """
    from backend.services import season_service
    loop = asyncio.get_event_loop()
    season = await loop.run_in_executor(None, season_service.get_season_summary)
    round_num = season['last_round']
    if year and year != season['stats_year']:
        events = await loop.run_in_executor(None, season_service.get_calendar, year)
        round_num = events[-1]['round_number'] if events and year < season['stats_year'] else None
    if not round_num:
        return {"story": None, "event_name": None}
    return await _get_or_create_story(year or season['stats_year'], round_num)
