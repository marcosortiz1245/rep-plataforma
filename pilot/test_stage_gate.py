"""Verify the hosted access layer without external services or real credentials."""
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient
from stage_gate import StageGate

inner = FastAPI()
secret = 'Synthetic-only-stage-gate-password-12345'

@inner.get('/healthz')
def health():
    return {'status': 'ok', 'mode': 'pilot'}

@inner.get('/admin')
def admin(request: Request):
    assert 'authorization' not in request.headers
    response = PlainTextResponse('synthetic route')
    response.set_cookie('rep_csrf', 'dummy', httponly=True, samesite='lax')
    return response

@inner.post('/registro')
def register():
    return PlainTextResponse('synthetic submission')

with TestClient(StageGate(inner, secret), base_url='https://testserver') as client:
    for path in ('/', '/admin', '/ingresar', '/logo.png', '/registro', '/docs'):
        response = client.get(path)
        assert response.status_code == 401
        assert 'Basic' in response.headers['www-authenticate']
        assert 'noindex' in response.headers['x-robots-tag']
    assert client.post('/registro').status_code == 401
    assert client.get('/admin', auth=('rep-staging', 'wrong')).status_code == 401
    assert client.get('/admin', auth=('wrong', secret)).status_code == 401
    assert client.get('/healthz').json() == {'status': 'ok', 'mode': 'pilot'}
    assert 'Disallow: /' in client.get('/robots.txt').text
    response = client.get('/admin', auth=('rep-staging', secret))
    assert response.status_code == 200
    assert 'Secure' in response.headers['set-cookie']
    assert 'HttpOnly' in response.headers['set-cookie']
    assert 'no-store' in response.headers['cache-control']
    assert 'noindex' in response.headers['x-robots-tag']
    assert client.post('/registro', auth=('rep-staging', secret)).status_code == 200
try:
    StageGate(inner, 'short')
    raise AssertionError('weak secret accepted')
except RuntimeError:
    pass
print('OK: staging access gate, secure cookies, denied anonymous requests, noindex, health and weak-secret rejection.')
