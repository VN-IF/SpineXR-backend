"""
app/schemas/user.py

Pydantic schemas for User-related API requests and responses.
Used by: admin.py (user management endpoints).
"""

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class UserOut(BaseModel):
    """Serialised user returned by API responses."""

    model_config = {"from_attributes": True}

    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    is_active: bool
    created_at: datetime


class UserInviteRequest(BaseModel):
    """Body for POST /v1/admin/users – invite a new user."""

    email: str
    full_name: str = Field(..., min_length=1, max_length=255)

    @field_validator("email")
    @classmethod
    def email_must_be_valid(cls, v: str) -> str:
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("Invalid email address.")
        return v.lower()


class UserUpdateRoleRequest(BaseModel):
    """Body for PATCH /v1/admin/users/{id}/role."""

    role: str = Field(..., pattern=r"^(doctor|admin)$")

    @field_validator("role")
    @classmethod
    def role_must_be_valid(cls, v: str) -> str:
        return v


class UserListResponse(BaseModel):
    """Paginated list of users."""

    items: list[UserOut]
    total: int
    page: int
    page_size: int
