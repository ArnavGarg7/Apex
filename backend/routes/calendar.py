"""
backend/routes/calendar.py
Race calendar and current-season summary.
"""
import asyncio
from fastapi import APIRouter, Depends
from backend.services import season_service
from backend.dependencies import require_auth

router = APIRouter()


# Must stay above '/{year}', or FastAPI would try to parse "season" as a year.
@router.get('/season')
async def get_season(user=Depends(require_auth)):
    """Next race, plus the latest season that has results."""
    return await asyncio.get_event_loop().run_in_executor(None, season_service.get_season_summary)


@router.get('/{year}')
async def get_calendar(year: int, user=Depends(require_auth)):
    """Race calendar for a season."""
    return await asyncio.get_event_loop().run_in_executor(None, season_service.get_calendar, year)
