"""Offline OpenViking scheduling contract. No database, model, or running bot."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from openviking.service import session_auto_commit as idle
from openviking.service import session_service as api

# Observed native Codex session policy, independent of server defaults.
POLICY = {
    "pending_token_threshold": 100000,
    "message_count_threshold": 0,
    "idle_timeout_seconds": 1800,
    "keep_recent_count": 0,
    "min_commit_interval_seconds": 0,
}


async def check(enabled, age, tokens, reason, expected):
    service = api.SessionService()
    config = api.SessionAutoCommitConfig()
    assert not config.enabled
    if enabled:
        config.enabled = True
    service.set_session_auto_commit_config(config)
    ctx = SimpleNamespace(account_id="fixture", user=SimpleNamespace(user_id="fixture"))
    meta = SimpleNamespace(
        auto_commit_policy=POLICY,
        pending_tokens=tokens,
        message_count=2 if tokens else 0,
        last_message_at=(datetime.now(UTC) - timedelta(seconds=age)).isoformat(),
    )
    meta.to_dict = lambda: vars(meta)
    session = SimpleNamespace(meta=meta, commit_async=AsyncMock())
    service.get = AsyncMock(return_value=session)
    tracker = SimpleNamespace(has_running=AsyncMock(return_value=False))
    with patch.object(api, "get_task_tracker", return_value=tracker):

        async def schedule():
            return await service.maybe_schedule_auto_commit(
                "synthetic", ctx, reason_hint=reason
            )

        assert await schedule() is expected, (enabled, age, tokens, reason)
        if expected:
            assert not await schedule()
            await asyncio.gather(*service._auto_commit_tasks)
            session.commit_async.assert_awaited_once()
            assert session.commit_async.await_args.kwargs["keep_recent_count"] == 0
        else:
            session.commit_async.assert_not_awaited()


async def scan():
    service = api.SessionService()
    config = api.SessionAutoCommitConfig(enabled=True)
    service.set_session_auto_commit_config(config)
    scheduler = idle.SessionAutoCommitScheduler(service, config)
    data = {
        "auto_commit_policy": POLICY,
        "pending_tokens": 42,
        "message_count": 2,
        "last_message_at": (datetime.now(UTC) - timedelta(minutes=31)).isoformat(),
    }
    meta = SimpleNamespace(**data, to_dict=lambda: data)
    session = SimpleNamespace(meta=meta, commit_async=AsyncMock())
    service.get = AsyncMock(return_value=session)

    async def paths(client):
        yield (
            "/local/fixture/user/fixture/sessions/synthetic" + idle.SESSION_META_SUFFIX
        )

    scheduler._iter_session_meta_paths = paths
    scheduler._get_agfs_client = lambda: SimpleNamespace(
        read=AsyncMock(return_value=json.dumps(data))
    )
    with patch.object(
        api,
        "get_task_tracker",
        return_value=SimpleNamespace(has_running=AsyncMock(return_value=False)),
    ):
        await scheduler._scan_once()
        await asyncio.gather(*service._auto_commit_tasks)
        session.commit_async.assert_awaited_once_with(
            keep_recent_count=0,
            persist_keep_recent_count=False,
            record_auto_commit_success=True,
        )
        assert service.get.await_args.args[0] == "synthetic"
    print("PASS: local scheduler scan to commit_async")


async def main():
    await scan()
    for enabled in (False, True):
        await check(enabled, 1700, 42, "idle_timeout", False)
        await check(enabled, 1900, 42, "idle_timeout", enabled)
        await check(enabled, 1900, 0, "idle_timeout", False)
        await check(enabled, 0, 100000, "message_write", False)
        await check(enabled, 0, 100001, "message_write", True)
    print("PASS: 10 scheduling cases including in-flight deduplication")


if __name__ == "__main__":
    asyncio.run(main())
