"""
app/models/_mixins.py

Reusable ORM mixins.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import ClassVar

from sqlalchemy import DateTime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column


def tombstone_value(value: str, *, max_len: int, when: datetime | None = None) -> str:
    """
    Return `value` with a UTC timestamp suffix appended (`_del_YYYYMMDDHHMMSS`).

    Used to free a globally-unique field on a row that is being soft-deleted,
    so a new active row can take over the original value. The original portion
    is truncated as needed so the result fits within `max_len`.
    """
    suffix = f"_del_{(when or datetime.now(timezone.utc)).strftime('%Y%m%d%H%M%S')}"
    max_orig = max(0, max_len - len(suffix))
    return f"{value[:max_orig]}{suffix}"


class SoftDeleteMixin:
    """
    Adds a `deleted_at` column and a `soft_delete(db)` method that cascades to
    the relationships listed in `__soft_delete_cascades__`.

    Each cascade target must itself inherit SoftDeleteMixin.  All rows in one
    cascade share the same `deleted_at` timestamp, so you can tell they were
    removed together.  Already-deleted rows are skipped (idempotent).

    The caller is responsible for `db.flush()` / `db.commit()` — the mixin
    only mutates in-session objects.

    Usage:
        class Case(SoftDeleteMixin, Base):
            __soft_delete_cascades__ = ("uploads",)
    """

    __soft_delete_cascades__: ClassVar[tuple[str, ...]] = ()

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    async def soft_delete(
        self,
        db: AsyncSession,
        *,
        when: datetime | None = None,
    ) -> None:
        if self.deleted_at is not None:
            return
        now = when or datetime.now(timezone.utc)
        self.deleted_at = now
        for rel_name in self.__soft_delete_cascades__:
            children = await getattr(self.awaitable_attrs, rel_name)
            for child in children:
                if isinstance(child, SoftDeleteMixin):
                    await child.soft_delete(db, when=now)
