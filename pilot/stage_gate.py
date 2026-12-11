"""Outer authentication gate for the synthetic REP staging environment."""
import base64
import hmac
from starlette.responses import PlainTextResponse


class StageGate:
    def __init__(self, inner, password):
        if not isinstance(password, str) or len(password) < 32:
            raise RuntimeError('Missing strong staging access secret')
        self.inner = inner
        self.expected = base64.b64encode(('rep-staging:' + password).encode('utf-8'))

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            return await self.inner(scope, receive, send)
        if scope['type'] == 'websocket':
            return await send({'type': 'websocket.close', 'code': 1008})
        if scope['type'] != 'http':
            return

        async def hardened_send(message):
            if message['type'] == 'http.response.start':
                headers = []
                controlled = {b'x-robots-tag', b'cache-control', b'strict-transport-security', b'referrer-policy', b'x-content-type-options', b'x-frame-options'}
                for key, value in message.get('headers', []):
                    if key.lower() in controlled:
                        continue
                    if key.lower() == b'set-cookie' and b'secure' not in {part.strip().lower() for part in value.split(b';')[1:]}:
                        value += b'; Secure'
                    headers.append((key, value))
                headers.extend([(b'x-robots-tag', b'noindex, nofollow, noarchive'), (b'cache-control', b'no-store'), (b'strict-transport-security', b'max-age=31536000'), (b'referrer-policy', b'no-referrer'), (b'x-content-type-options', b'nosniff'), (b'x-frame-options', b'DENY')])
                message = dict(message, headers=headers)
            await send(message)

        if scope['path'] == '/robots.txt' and scope['method'] in ('GET', 'HEAD'):
            return await PlainTextResponse('User-agent: *\nDisallow: /\n')(scope, receive, hardened_send)
        if scope['path'] == '/healthz' and scope['method'] in ('GET', 'HEAD'):
            return await self.inner(scope, receive, hardened_send)
        headers = [v for k, v in scope.get('headers', []) if k.lower() == b'authorization']
        parts = headers[0].split(b' ', 1) if len(headers) == 1 else []
        if not (len(parts) == 2 and parts[0].lower() == b'basic' and hmac.compare_digest(parts[1], self.expected)):
            return await PlainTextResponse('Acceso restringido al piloto REP. No ingrese datos reales.', status_code=401, headers={'WWW-Authenticate': 'Basic realm="REP staging", charset="UTF-8"'})(scope, receive, hardened_send)
        clean = dict(scope, headers=[(k, v) for k, v in scope['headers'] if k.lower() != b'authorization'])
        return await self.inner(clean, receive, hardened_send)
