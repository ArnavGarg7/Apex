"""
backend/services/firebase_service.py
Firebase Admin SDK token verification.
"""
import firebase_admin
from firebase_admin import credentials, auth as fb_auth
from backend.config import get_settings
import logging

logger = logging.getLogger(__name__)

_initialized = False
DEV_USER = {"uid": "dev-user", "email": "dev@apex.app", "name": "Dev User"}


def _init_firebase():
    global _initialized
    if _initialized:
        return
    settings = get_settings()
    if settings.FIREBASE_SERVICE_ACCOUNT_PATH:
        cred = credentials.Certificate(settings.FIREBASE_SERVICE_ACCOUNT_PATH)
        firebase_admin.initialize_app(cred)
    elif settings.FIREBASE_CREDENTIALS_JSON:
        import json
        cred = credentials.Certificate(json.loads(settings.FIREBASE_CREDENTIALS_JSON))
        firebase_admin.initialize_app(cred)
    else:
        logger.warning("No Firebase credentials found: only development mode can sign in")
        _initialized = True
        return
    _initialized = True


async def verify_token(token: str) -> dict | None:
    """
    Verify a Firebase ID token.
    Returns decoded claims dict on success, None on failure.

    Only local development accepts placeholder tokens. Everywhere else a token must
    be a real one: missing credentials or any error means "not signed in".
    """
    development = get_settings().APP_ENV == "development"
    if development and len(token.split('.')) != 3:  # not a JWT, e.g. "dummy-token"
        return DEV_USER
    try:
        _init_firebase()
        return fb_auth.verify_id_token(token)
    except Exception as e:
        logger.warning(f"Token verification failed: {e}")
        return DEV_USER if development else None
