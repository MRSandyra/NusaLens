import asyncio
from unittest.mock import patch

import pytest

import nusalens.api.app as api
from nusalens.config import settings


def test_queue_preserves_fifo_and_rejects_work_beyond_bound():
    async def scenario():
        middleware = api.PublicAccessMiddleware(None)
        never = asyncio.Event()
        async def receive():
            await never.wait()
        assert await middleware.acquire(receive)
        order = []
        async def queued(number):
            assert await middleware.acquire(receive)
            order.append(number)
            middleware.slots.release()
        first = asyncio.create_task(queued(1))
        await asyncio.sleep(.02)
        second = asyncio.create_task(queued(2))
        await asyncio.sleep(.02)
        assert len(middleware.waiters) == 2
        rejection = {}
        assert await middleware.acquire(receive, rejection) is False
        assert rejection == {"code": "capacity_full"}
        middleware.slots.release()
        await asyncio.gather(first, second)
        assert order == [1, 2] and not middleware.waiters
    with patch.object(settings, "api_max_queued", 2):
        asyncio.run(scenario())


@pytest.mark.parametrize("exit_mode", ["timeout", "cancel", "disconnect"])
def test_waiting_exit_does_not_leak_capacity(exit_mode):
    async def scenario():
        middleware = api.PublicAccessMiddleware(None)
        disconnected = asyncio.Event()
        async def receive():
            await disconnected.wait()
            return {"type": "http.disconnect"}
        assert await middleware.acquire(receive)
        rejection = {}
        waiting = asyncio.create_task(middleware.acquire(receive, rejection))
        await asyncio.sleep(.02)
        if exit_mode == "cancel":
            waiting.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiting
        else:
            if exit_mode == "disconnect":
                disconnected.set()
            assert await waiting is False
            assert rejection["code"] == ("client_disconnected" if exit_mode == "disconnect" else "queue_wait_expired")
        assert not middleware.waiters
        middleware.slots.release()
        assert await middleware.acquire(receive)
        middleware.slots.release()
    with (patch.object(settings, "api_max_queued", 1),
          patch.object(settings, "api_queue_wait_s", .05)):
        asyncio.run(scenario())


def test_public_preload_finishes_before_requests_are_accepted(monkeypatch):
    called = []
    monkeypatch.setattr(api, "get_pipeline", lambda: called.append("loaded"))
    async def scenario():
        async with api.lifespan(api.app):
            assert called == ["loaded"]
    from pydantic import SecretStr
    with (patch.object(settings, "api_public_mode", True), patch.object(settings, "api_preload_models", True),
          patch.object(settings, "api_key", SecretStr("x" * 40)),
          patch.object(settings, "db_password", "fixture"), patch.object(settings, "db_ro_password", "fixture")):
        asyncio.run(scenario())


@pytest.mark.parametrize("size,wait", [(-1, 24), (33, 24), (4, 0), (4, 31)])
def test_startup_rejects_unbounded_queue_configuration(size, wait):
    async def scenario():
        async with api.lifespan(api.app):
            pytest.fail("invalid queue configuration accepted")
    with (patch.object(settings, "api_public_mode", False), patch.object(settings, "api_max_queued", size),
          patch.object(settings, "api_queue_wait_s", wait)):
        with pytest.raises(RuntimeError, match="queue"):
            asyncio.run(scenario())
