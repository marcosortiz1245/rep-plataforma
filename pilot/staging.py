"""Hosted pilot only. Refuse to start without the dedicated Postgres and secrets."""
import os
from urllib.parse import urlsplit
from stage_gate import StageGate


def validate_environment():
    if os.getenv('REP_ENV') != 'staging':
        raise RuntimeError('Hosted staging requires REP_ENV=staging')
    url = urlsplit(os.getenv('DATABASE_URL', ''))
    if url.scheme not in ('postgres', 'postgresql', 'postgresql+psycopg') or not url.hostname or not url.username or not url.password or not url.path.strip('/'):
        raise RuntimeError('Staging requires a dedicated PostgreSQL connection; SQLite fallback prohibited')
    keys = ('REP_STAGE_PASSWORD', 'REP_ADMIN_PASSWORD', 'REP_INVITE_CODE')
    values = [os.getenv(key, '') for key in keys]
    if any(not 32 <= len(value) <= 128 for value in values) or len(set(values)) != len(values):
        raise RuntimeError('Staging requires distinct generated secrets')
    if not os.getenv('REP_ADMIN_EMAIL', '').endswith('.test'):
        raise RuntimeError('Staging administrator must use a synthetic address')


validate_environment()
from app import app as inner
app = StageGate(inner, os.environ['REP_STAGE_PASSWORD'])
