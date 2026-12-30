"""
backend/services/season_service.py

One place that knows which season we are in. Handles the winter break, when the
finished season has the results and the next season has the upcoming race.
"""
import logging
import time
from datetime import datetime, timedelta, timezone

from backend.services import fastf1_service as ff1
from backend.services import openf1_history

logger = logging.getLogger(__name__)

_TTL = 6 * 3600
_RETRY = 5 * 60          # retry sooner when we had to use the built-in calendar
_calendars: dict = {}    # year -> (expires_at, events)

# Built-in copy of the 2027 calendar (OpenF1, 30 Dec 2026), used only if both
# online sources are down. (event, country, location, sprint weekend, race start UTC)
_BUILT_IN = {
    2027: [
        ('Bahrain Grand Prix', 'Bahrain', 'Bahrain', True, '2027-03-14T15:00:00Z'),
        ('Saudi Arabian Grand Prix', 'Saudi Arabia', 'Jeddah', False, '2027-03-21T18:00:00Z'),
        ('Australian Grand Prix', 'Australia', 'Melbourne', True, '2027-04-04T05:00:00Z'),
        ('Japanese Grand Prix', 'Japan', 'Suzuka', True, '2027-04-11T06:00:00Z'),
        ('Chinese Grand Prix', 'China', 'Shanghai', False, '2027-04-18T07:00:00Z'),
        ('Miami Grand Prix', 'United States', 'Miami Gardens', False, '2027-05-02T20:00:00Z'),
        ('Canadian Grand Prix', 'Canada', 'Montréal', True, '2027-05-23T19:00:00Z'),
        ('Monaco Grand Prix', 'Monaco', 'Monte Carlo', True, '2027-06-06T13:00:00Z'),
        ('Portuguese Grand Prix', 'Portugal', 'Portimão', False, '2027-06-20T14:00:00Z'),
        ('British Grand Prix', 'United Kingdom', 'Silverstone', True, '2027-07-04T14:00:00Z'),
        ('Austrian Grand Prix', 'Austria', 'Spielberg', False, '2027-07-11T13:00:00Z'),
        ('Belgian Grand Prix', 'Belgium', 'Spa-Francorchamps', False, '2027-07-25T13:00:00Z'),
        ('Hungarian Grand Prix', 'Hungary', 'Budapest', False, '2027-08-01T13:00:00Z'),
        ('Italian Grand Prix', 'Italy', 'Monza', True, '2027-09-05T13:00:00Z'),
        ('Spanish Grand Prix', 'Spain', 'Madrid', False, '2027-09-12T13:00:00Z'),
        ('Azerbaijan Grand Prix', 'Azerbaijan', 'Baku', False, '2027-09-26T11:00:00Z'),
        ('Turkish Grand Prix', 'Turkey', 'Istanbul', False, '2027-10-03T12:00:00Z'),
        ('Singapore Grand Prix', 'Singapore', 'Marina Bay', False, '2027-10-10T12:00:00Z'),
        ('United States Grand Prix', 'United States', 'Austin', False, '2027-10-24T20:00:00Z'),
        ('Mexico City Grand Prix', 'Mexico', 'Mexico City', False, '2027-10-31T20:00:00Z'),
        ('São Paulo Grand Prix', 'Brazil', 'São Paulo', True, '2027-11-07T17:00:00Z'),
        ('Las Vegas Grand Prix', 'United States', 'Las Vegas', False, '2027-11-21T04:00:00Z'),
        ('Qatar Grand Prix', 'Qatar', 'Lusail', True, '2027-12-05T16:00:00Z'),
        ('Abu Dhabi Grand Prix', 'United Arab Emirates', 'Yas Marina', True, '2027-12-12T13:00:00Z'),
    ],
}


def _built_in(year: int) -> list:
    return [
        {'round_number': i, 'event_name': name, 'country': country, 'location': location,
         'event_format': 'sprint_qualifying' if sprint else 'conventional', 'session5_date': start}
        for i, (name, country, location, sprint, start) in enumerate(_BUILT_IN.get(year, []), 1)
    ]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def get_calendar(year: int) -> list:
    """
    Race calendar for any season.
    Past seasons: FastF1, then OpenF1. Current and future seasons: OpenF1 first,
    because FastF1 publishes a season's schedule file late (2027 was still
    missing in Dec 2026, which is why "next race" used to be empty).
    """
    cached = _calendars.get(year)
    if cached and time.time() < cached[0]:
        return cached[1]

    sources = [ff1.get_calendar, openf1_history.get_calendar]
    if year >= _now().year:
        sources.reverse()
    for source in sources:
        try:
            events = source(year)
        except Exception as e:
            logger.warning(f'{source.__module__} calendar failed ({year}): {e}')
            continue
        if events:
            _calendars[year] = (time.time() + _TTL, events)
            return events

    events = cached[1] if cached else _built_in(year)
    if events:
        _calendars[year] = (time.time() + _RETRY, events)
    return events


def _start(event: dict):
    value = event.get('session5_date')
    return datetime.fromisoformat(value.replace('Z', '+00:00')) if value else None


def get_season_summary() -> dict:
    """
    stats_year - latest season with a finished race (standings, results, stories)
    next_race  - next race to come, from this season or the next one
    """
    now = _now()
    current = get_calendar(now.year)
    # A race counts as completed three hours after lights out
    completed = [e for e in current if _start(e) and _start(e) + timedelta(hours=3) < now]
    stats_year, stats_events = now.year, current
    if not completed:
        stats_year, stats_events = now.year - 1, get_calendar(now.year - 1)
        completed = stats_events

    next_race = None
    for year in (now.year, now.year + 1):
        upcoming = [e for e in get_calendar(year) if _start(e) and _start(e) > now]
        if upcoming:
            next_race = {**min(upcoming, key=_start), 'season': year}
            break

    return {
        'stats_year':       stats_year,
        'races_completed':  len(completed),
        'races_total':      len(stats_events),
        'last_round':       completed[-1]['round_number'] if completed else None,
        'next_race':        next_race,
        'calendar_year':    next_race['season'] if next_race else now.year,
    }
