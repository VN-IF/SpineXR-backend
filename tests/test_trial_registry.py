"""
tests/test_trial_registry.py

Pure unit tests for app.core.trial_registry — the in-memory run_id -> result
correlation used by BE-P1-03. No DB, no HTTP, no S3.

Contract:
  • register(run_id) opens a slot.
  • resolve(run_id, ...) fills it and wakes up any waiter.
  • wait_for(run_id, timeout) blocks until resolve() or timeout, then always
    cleans up (idempotent - a slot can't leak / be waited on twice).
  • resolve() on an unknown/late run_id must be a silent no-op (never raise) —
    e.g. a callback that arrives after wait_for() already timed out.
"""

from __future__ import annotations

import asyncio

import pytest

from app.core import trial_registry


async def test_wait_for_returns_resolved_result() -> None:
    run_id = "11111111-1111-1111-1111-111111111111"
    trial_registry.register(run_id)

    trial_registry.resolve(run_id, result={"detections": []}, error=None)

    result, error = await trial_registry.wait_for(run_id, timeout=1)
    assert result == {"detections": []}
    assert error is None


async def test_wait_for_returns_error() -> None:
    run_id = "22222222-2222-2222-2222-222222222222"
    trial_registry.register(run_id)

    trial_registry.resolve(run_id, result=None, error="AI inference failed")

    result, error = await trial_registry.wait_for(run_id, timeout=1)
    assert result is None
    assert error == "AI inference failed"


async def test_wait_for_times_out_when_never_resolved() -> None:
    run_id = "33333333-3333-3333-3333-333333333333"
    trial_registry.register(run_id)

    with pytest.raises(TimeoutError):
        await trial_registry.wait_for(run_id, timeout=0.05)


async def test_wait_for_cleans_up_slot_after_success() -> None:
    run_id = "44444444-4444-4444-4444-444444444444"
    trial_registry.register(run_id)
    trial_registry.resolve(run_id, result={"ok": True}, error=None)
    await trial_registry.wait_for(run_id, timeout=1)

    assert not trial_registry.is_registered(run_id)


async def test_wait_for_cleans_up_slot_after_timeout() -> None:
    run_id = "55555555-5555-5555-5555-555555555555"
    trial_registry.register(run_id)
    with pytest.raises(TimeoutError):
        await trial_registry.wait_for(run_id, timeout=0.05)

    assert not trial_registry.is_registered(run_id)


async def test_resolve_on_unknown_run_id_is_a_silent_noop() -> None:
    trial_registry.resolve("does-not-exist", result={"x": 1}, error=None)  # must not raise


async def test_late_resolve_after_timeout_does_not_raise() -> None:
    run_id = "66666666-6666-6666-6666-666666666666"
    trial_registry.register(run_id)
    with pytest.raises(TimeoutError):
        await trial_registry.wait_for(run_id, timeout=0.05)

    # Callback arrives late, after the slot was already cleaned up.
    trial_registry.resolve(run_id, result={"late": True}, error=None)


async def test_discard_removes_a_registered_slot() -> None:
    run_id = "77777777-7777-7777-7777-777777777777"
    trial_registry.register(run_id)
    trial_registry.discard(run_id)
    assert not trial_registry.is_registered(run_id)


async def test_concurrent_waiters_do_not_interfere() -> None:
    run_a, run_b = "aaaa", "bbbb"
    trial_registry.register(run_a)
    trial_registry.register(run_b)

    trial_registry.resolve(run_a, result={"which": "a"}, error=None)
    trial_registry.resolve(run_b, result={"which": "b"}, error=None)

    result_a, result_b = await asyncio.gather(
        trial_registry.wait_for(run_a, timeout=1),
        trial_registry.wait_for(run_b, timeout=1),
    )
    assert result_a[0] == {"which": "a"}
    assert result_b[0] == {"which": "b"}
