"""
backend/config.py
Environment configuration loader.
"""
from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Firebase — choose one of: service account path OR inline JSON
    FIREBASE_SERVICE_ACCOUNT_PATH: str = ''
    FIREBASE_CREDENTIALS_JSON: str = ''   # JSON string of the service account

    # OpenWeatherMap
    OPENWEATHER_API_KEY: str = ''

    # FastF1 cache
    FF1_CACHE_PATH: str = './data/ff1_cache'

    # App
    # 'development' accepts placeholder sign-ins, so it must be opted into via .env
    APP_ENV: str = 'production'
    CORS_ORIGINS: str = 'http://localhost:5173'

    # Gemini
    GEMINI_API_KEY: str = ''
    # Google retires models regularly (gemini-2.0-flash was shut down 1 Jun 2026).
    # Override with the GEMINI_MODEL env var instead of editing code.
    GEMINI_MODEL: str = 'gemini-3.6-flash'

    # ── Live Collector Relay ─────────────────────────────────────────────
    # When True, the backend does NOT connect to the F1 SignalR stream itself
    # (Cloud Run's datacenter IP is 403-blocked). Instead it receives live
    # frames pushed to POST /api/live/ingest by a local relay running on an
    # unblocked residential IP. Set to 'true' on Cloud Run.
    DISABLE_LIVE_SIGNALR: bool = False
    # Shared secret the local relay must present (header: X-Ingest-Secret)
    # to push frames into POST /api/live/ingest. Ingest is disabled if empty.
    # Also used to authenticate the historical agent proxy (header X-Agent-Secret).
    LIVE_INGEST_SECRET: str = ''

    # ── Historical Agent Proxy ───────────────────────────────────────────
    # FastF1 fetches from livetiming.formula1.com, which 403-blocks Cloud Run's
    # datacenter IP. When this is set (e.g. an HTTPS tunnel to f1_local_agent.py
    # running on a residential IP), the FastF1-backed historical/circuit routes
    # are transparently proxied there instead of executed locally. Empty = run
    # FastF1 in-process (correct for local dev, where the IP isn't blocked).
    HISTORICAL_UPSTREAM_URL: str = ''

    class Config:
        env_file = '.env'
        env_file_encoding = 'utf-8'
        extra = 'ignore'


@lru_cache()
def get_settings() -> Settings:
    return Settings()
