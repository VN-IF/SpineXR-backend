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
