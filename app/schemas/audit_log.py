"""
app/schemas/audit_log.py

Pydantic schemas for audit log API responses.
Used by: admin.py (GET /v1/admin/audit-logs).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AuditLogOut(BaseModel):
    """Serialised audit log entry returned by API responses."""

    model_config = {"from_attributes": True}

    id: int
    user_id: uuid.UUID | None
    action: str
    resource_id: uuid.UUID | None
    # AuditLog model stores the column under attribute name `metadata_`
    # because `metadata` clashes with SQLAlchemy's declarative base.
    metadata: dict | None = Field(default=None, validation_alias="metadata_")
    created_at: datetime


class AuditLogListResponse(BaseModel):
    """Paginated list of audit log entries."""

    items: list[AuditLogOut]
    total: int
    page: int
    page_size: int
