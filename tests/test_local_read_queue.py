import asyncio
from unittest.mock import Mock

import pytest
from telethon.errors import FloodWaitError

from telegram_mcp import runtime


@pytest.mark.asyncio
async def test_short_read_pacing_waits_then_calls_once(monkeypatch):
    deferrals = iter([(12.0, False), None])
    monkeypatch.setattr(runtime, "_floodgate_defer", lambda *_: next(deferrals))
    settle = Mock()
    monkeypatch.setattr(runtime, "_floodgate_settle", settle)
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(runtime.asyncio, "sleep", sleep)
    calls = []

    @runtime.queue_local_pacing
    @runtime.with_account(readonly=True)
    async def reader(account=None):
        calls.append(account)
        return "ok"

    assert await reader() == "ok"
    assert sleeps == [12.0] and calls == [None]
    assert settle.call_count == 2  # deferred trial released, then the actual result
    assert runtime._LOCAL_PACING_DEADLINE.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("deferred", [(25.0, False), (1.0, True)])
async def test_long_wait_or_breaker_is_not_bypassed(monkeypatch, deferred):
    monkeypatch.setattr(runtime, "_floodgate_defer", lambda *_: deferred)
    sleeps, calls = [], []

    async def sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(runtime.asyncio, "sleep", sleep)

    @runtime.queue_local_pacing
    @runtime.with_account(readonly=True)
    async def reader(account=None):
        calls.append(account)
        return "unexpected"

    assert "Rate limit exceeded" in await reader()
    assert not sleeps and not calls


@pytest.mark.asyncio
async def test_real_flood_reply_is_never_automatically_retried(monkeypatch):
    monkeypatch.setattr(runtime, "_floodgate_defer", lambda *_: None)
    calls = []

    @runtime.queue_local_pacing
    @runtime.with_account(readonly=True)
    async def reader(account=None):
        calls.append(account)
        return runtime.log_and_format_error("reader", FloodWaitError(None, capture=60))

    assert "FloodWait" in await reader()
    assert calls == [None]


@pytest.mark.asyncio
async def test_cancelled_wait_does_not_execute_the_reader(monkeypatch):
    started = asyncio.Event()
    blocker = asyncio.Event()
    monkeypatch.setattr(runtime, "_floodgate_defer", lambda *_: (2.0, False))

    async def sleep(seconds):
        started.set()
        await blocker.wait()

    monkeypatch.setattr(runtime.asyncio, "sleep", sleep)
    calls = []

    @runtime.queue_local_pacing
    @runtime.with_account(readonly=True)
    async def reader(account=None):
        calls.append(account)

    task = asyncio.create_task(reader())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not calls and runtime._LOCAL_PACING_DEADLINE.get() is None
