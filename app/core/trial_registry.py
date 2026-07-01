"""
app/core/trial_registry.py

In-memory run_id -> result correlation for Trial (Phase 1) inference — BE-P1-03.

The AI service (Modal) is dispatched with a callback_url that hits a trial
callback route (app/api/v1/internal.py), which calls resolve() here instead of
writing to the DB. The original request handler (trial_inference_service) is
blocked in wait_for() on the same run_id and wakes up once resolve() fires.

Single-process only: this dict lives in one Python process's memory, matching
GĐ1's "ephemeral, no persistence" design. If Trial is ever scaled to multiple
backend instances, this needs to move to a shared store (e.g. Redis pub/sub) —
a single instance is fine for the Phase 1 trial deployment.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class _Slot:
    event: asyncio.Event = field(default_factory=asyncio.Event)
    result: dict | None = None
    error: str | None = None


_slots: dict[str, _Slot] = {}


def register(run_id: str) -> None:
    """Open a slot for `run_id` before dispatching to the AI service."""
    _slots[run_id] = _Slot()


def is_registered(run_id: str) -> bool:
    return run_id in _slots


def resolve(run_id: str, *, result: dict | None, error: str | None) -> None:
    """
    Fill the slot for `run_id` and wake any waiter.

    Silent no-op if `run_id` isn't registered — covers a callback that arrives
    after wait_for() already timed out and cleaned up the slot, or a stray/
    duplicate callback. Never raises: this is called from the internal
    callback route and must not turn a late callback into a 500.
    """
    slot = _slots.get(run_id)
    if slot is None:
        logger.warning("trial_registry.resolve: unknown or already-cleaned-up run_id=%s", run_id)
        return
    slot.result = result
    slot.error = error
    slot.event.set()


def discard(run_id: str) -> None:
    """Remove a slot without waiting on it (e.g. dispatch failed immediately)."""
    _slots.pop(run_id, None)


async def wait_for(run_id: str, *, timeout: float) -> tuple[dict | None, str | None]:
    """
    Block until resolve(run_id, ...) fires or `timeout` seconds elapse.

    Always removes the slot before returning (success or timeout) so it can
    never be waited on twice or leak. Raises TimeoutError on timeout.
    """
    slot = _slots[run_id]
    try:
        await asyncio.wait_for(slot.event.wait(), timeout=timeout)
    finally:
        _slots.pop(run_id, None)
    return slot.result, slot.error
