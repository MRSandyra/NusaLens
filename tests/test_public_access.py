import asyncio
from unittest.mock import patch

from pydantic import SecretStr
import pytest

from nusalens.api.app import PublicAccessMiddleware, lifespan, app
from nusalens.config import settings

KEY = 'test-only-secret-' + 'x' * 32


async def ok(scope, receive, send):
    await send({'type':'http.response.start','status':200,'headers':[]})
    await send({'type':'http.response.body','body':b'{}'})


async def request(middleware, headers=None, body=b'', path='/ask'):
    messages=[]
    received=False
    async def receive():
        nonlocal received
        if received:
            return {'type':'http.disconnect'}
        received=True
        return {'type':'http.request','body':body,'more_body':False}
    async def send(message):
        messages.append(message)
    await middleware({'type':'http','path':path,'headers':headers or [],'client':('127.0.0.1',1)},receive,send)
    return next(m['status'] for m in messages if m['type']=='http.response.start')


@pytest.mark.parametrize('header', [b'',b'Bearer wrong',b'Bearer \xff'])
def test_public_requests_require_valid_key(header):
    with patch.object(settings,'api_public_mode',True), patch.object(settings,'api_key',SecretStr(KEY)):
        assert asyncio.run(request(PublicAccessMiddleware(ok), [(b'authorization',header)]))==401


def test_valid_key_is_accepted_and_missing_configuration_fails_closed():
    with patch.object(settings,'api_public_mode',True), patch.object(settings,'api_key',SecretStr(KEY)):
        assert asyncio.run(request(PublicAccessMiddleware(ok), [(b'authorization',b'Bearer '+KEY.encode())]))==200
    with patch.object(settings,'api_public_mode',True), patch.object(settings,'api_key',SecretStr('')):
        assert asyncio.run(request(PublicAccessMiddleware(ok)))==503


def test_oversized_chunked_body_rejected_without_content_length():
    with patch.object(settings,'api_public_mode',False),patch.object(settings,'api_max_body_bytes',8):
        assert asyncio.run(request(PublicAccessMiddleware(ok),body=b'x'*9))==413


def test_concurrency_rejects_excess_work_and_releases_slot_after_error():
    async def scenario():
        entered=asyncio.Event()
        release=asyncio.Event()
        async def blocked(scope,receive,send):
            entered.set()
            await release.wait()
            await ok(scope,receive,send)
        middleware=PublicAccessMiddleware(blocked)
        first=asyncio.create_task(request(middleware))
        await entered.wait()
        assert await request(middleware)==503
        release.set()
        assert await first==200
        middleware.app=ok
        assert await request(middleware)==200
        async def error(*args):
            raise RuntimeError('fixture')
        middleware.app=error
        with pytest.raises(RuntimeError):
            await request(middleware)
        middleware.app=ok
        assert await request(middleware)==200
    with (patch.object(settings,'api_public_mode',False),patch.object(settings,'api_max_concurrent',1),
          patch.object(settings,'api_max_queued',0)):
        asyncio.run(scenario())


def test_public_startup_rejects_short_secret():
    async def scenario():
        async with lifespan(app):
            pytest.fail('public startup must fail')
    with patch.object(settings,'api_public_mode',True),patch.object(settings,'api_key',SecretStr('short')):
        with pytest.raises(RuntimeError,match='API_KEY'):
            asyncio.run(scenario())


def test_public_startup_rejects_development_database_credentials():
    async def scenario():
        async with lifespan(app):
            pytest.fail('development credentials must be rejected')
    with (patch.object(settings,'api_public_mode',True),patch.object(settings,'api_key',SecretStr(KEY)),
          patch.object(settings,'db_password','nusalens')):
        with pytest.raises(RuntimeError,match='database credentials'):
            asyncio.run(scenario())
