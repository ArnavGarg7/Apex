"""API behaviour with the outside services replaced by fakes."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend import config, dependencies
from backend.routes import live, storyteller
from backend.services import fastf1_service, firebase_service, openf1_history, openf1_service, season_service

SIGNED_IN = {'Authorization': 'Bearer good'}


@pytest.fixture
def client(monkeypatch):
    async def verify(token):
        return {'uid': 'someone'} if token == 'good' else None
    monkeypatch.setattr(dependencies, 'verify_token', verify)
    season_service._calendars.clear()
    live._session_cache.update(expires=0.0, data=None)
    return TestClient(main.app)


# --- Sign-in ------------------------------------------------------------------

@pytest.mark.parametrize('environment, token, allowed', [
    ('production', 'dummy-token', False), ('production', 'dev-token', False), ('production', 'a.b.c', False),
    ('staging', 'dummy-token', False), ('development', 'dummy-token', True),
])
def test_placeholder_tokens_only_work_in_development(monkeypatch, environment, token, allowed):
    monkeypatch.setattr(firebase_service, 'get_settings', lambda: config.Settings(
        _env_file=None, APP_ENV=environment, FIREBASE_SERVICE_ACCOUNT_PATH='', FIREBASE_CREDENTIALS_JSON=''))
    assert bool(asyncio.run(firebase_service.verify_token(token))) is allowed


def test_production_is_the_default(monkeypatch):
    monkeypatch.delenv('APP_ENV', raising=False)
    assert config.Settings(_env_file=None).APP_ENV == 'production'


def test_every_data_route_needs_sign_in(client):
    # /ingest checks the relay secret and /stream checks a token in the query string
    own_check = {'/api/health', '/api/live/ingest', '/api/live/stream'}
    for path, methods in client.get('/openapi.json').json()['paths'].items():
        if path not in own_check:
            for method, spec in methods.items():
                assert spec.get('security'), f'{method.upper()} {path} is open to everyone'
    assert client.get('/api/story/latest').status_code in (401, 403)
    assert client.get('/api/live/stream').status_code == 401


# --- Season -------------------------------------------------------------------

@pytest.mark.parametrize('today, stats_year, next_race', [
    ((2026, 12, 30), 2026, 'Bahrain Grand Prix'),
    ((2027, 1, 5), 2026, 'Bahrain Grand Prix'),
    ((2027, 3, 15), 2027, 'Saudi Arabian Grand Prix'),
])
def test_next_race_across_the_winter_break(client, monkeypatch, today, stats_year, next_race):
    finished = [{'round_number': 1, 'event_name': 'Abu Dhabi Grand Prix', 'session5_date': '2026-12-06T13:00:00Z'}]
    monkeypatch.setattr(fastf1_service, 'get_calendar', lambda year: finished if year == 2026 else [])
    monkeypatch.setattr(openf1_history, 'get_calendar', lambda year: [])  # down: use the built-in 2027 calendar
    monkeypatch.setattr(season_service, '_now', lambda: datetime(*today, tzinfo=timezone.utc))
    season = client.get('/api/calendar/season', headers=SIGNED_IN).json()
    assert season['stats_year'] == stats_year and season['next_race']['event_name'] == next_race


def test_an_openf1_outage_is_not_a_live_race(client, monkeypatch):
    calls = []

    async def outage(*args):
        calls.append(1)
        raise RuntimeError('timeout')
    monkeypatch.setattr(openf1_service, 'get_session_status', outage)
    monkeypatch.setattr(fastf1_service, 'get_current_event_info', lambda year: {'session_name': 'Race'})
    for _ in range(3):
        assert client.get('/api/live/session', headers=SIGNED_IN).json()['is_live'] is False
    assert len(calls) == 1  # shared between visitors


# --- Compare ------------------------------------------------------------------

def test_compare_telemetry(client, monkeypatch):
    start = datetime(2026, 12, 5, 14, tzinfo=timezone.utc)

    def openf1(endpoint, **params):
        if endpoint == 'laps':
            return [{'lap_number': 1, 'lap_duration': 95.0, 'date_start': start.isoformat()},
                    {'lap_number': 2, 'lap_duration': 85.0, 'date_start': (start + timedelta(seconds=95)).isoformat()}]
        assert params['date>'] == (start + timedelta(seconds=95)).isoformat()  # the faster lap
        return [{'date': (start + timedelta(seconds=95 + i / 4)).isoformat(), 'speed': 216, 'throttle': 104} for i in range(5)]
    monkeypatch.setattr(openf1_history, '_find_session', lambda *a: {'session_key': 1})
    monkeypatch.setattr(openf1_history, '_driver_numbers', lambda key: {'NOR': 1})
    monkeypatch.setattr(openf1_history, '_openf1', openf1)
    url = '/api/historical/telemetry-compare?year=2026&round=1&driver1=NOR&driver2=VER'
    nor = client.get(url, headers=SIGNED_IN).json()['NOR']
    assert nor['lap_time'] == 85.0
    assert nor['telemetry'][-1]['distance'] == 60.0 and nor['telemetry'][0]['throttle'] == 100


def test_seasons_without_lap_data_say_so(client, monkeypatch):
    monkeypatch.setattr(fastf1_service, 'get_telemetry_comparison', lambda *a: {'NOR': {'telemetry': []}})
    url = '/api/historical/telemetry-compare?year=2019&round=1&driver1=NOR&driver2=VER'
    reply = client.get(url, headers=SIGNED_IN)
    assert reply.status_code == 503 and '2023 onwards' in reply.json()['detail']


# --- AI story -----------------------------------------------------------------

def test_story_is_written_once(client, monkeypatch, tmp_path):
    written = []
    monkeypatch.setattr(storyteller, 'STORY_CACHE_DIR', tmp_path)
    monkeypatch.setattr(storyteller, '_generate_story',
                        lambda y, r: written.append(1) or {'round': r, 'story': 'What a race.', 'ai_generated': True})
    for _ in range(2):
        assert client.get('/api/story/race?year=2026&round=5', headers=SIGNED_IN).json()['story'] == 'What a race.'
    assert len(written) == 1
