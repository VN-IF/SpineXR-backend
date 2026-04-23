"""
app/db/seed.py

Development sample-data seeder.

Run automatically at startup when SEED_DATA=true.  Idempotent: checks for
existing rows before inserting, so re-running never duplicates data.

Sample data created
───────────────────
Users  (4):
  admin@spinexr.local       role=admin    password=Admin123!
  dr.carter@spinexr.local   role=doctor   password=Doctor123!
  dr.mitchell@spinexr.local role=doctor   password=Doctor123!
  user@gmail.com            role=doctor   password=User123

Cases  (5):
  3 cases owned by dr.carter, 2 cases owned by dr.mitchell
"""

import logging
import uuid

import bcrypt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.case import Case
from app.models.user import User

logger = logging.getLogger(__name__)


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()

# ── Seed fixtures ─────────────────────────────────────────────────────────────

_USERS: list[dict] = [
    {
        "id": uuid.UUID("00000000-0000-0000-0000-000000000010"),
        "email": "admin@spinexr.local",
        "full_name": "SpineXR Admin",
        "role": "admin",
        "password": "Admin123!",
    },
    {
        "id": uuid.UUID("00000000-0000-0000-0000-000000000011"),
        "email": "dr.carter@spinexr.local",
        "full_name": "Dr. John Carter",
        "role": "doctor",
        "password": "Doctor123!",
    },
    {
        "id": uuid.UUID("00000000-0000-0000-0000-000000000012"),
        "email": "dr.mitchell@spinexr.local",
        "full_name": "Dr. Sarah Mitchell",
        "role": "doctor",
        "password": "Doctor123!",
    },
    {
        "id": uuid.UUID("00000000-0000-0000-0000-000000000013"),
        "email": "user@gmail.com",
        "full_name": "Test User",
        "role": "doctor",
        "password": "User123",
    },
]

_CASES: list[dict] = [
    # dr.carter's cases
    {
        "id": uuid.UUID("00000000-0000-0000-0001-000000000001"),
        "created_by": uuid.UUID("00000000-0000-0000-0000-000000000011"),
        "patient_code": "PT-001",
        "notes": "Chronic lower back pain. X-ray ordered for routine evaluation.",
    },
    {
        "id": uuid.UUID("00000000-0000-0000-0001-000000000002"),
        "created_by": uuid.UUID("00000000-0000-0000-0000-000000000011"),
        "patient_code": "PT-002",
        "notes": "Suspected lumbar spondylosis at L4-L5.",
    },
    {
        "id": uuid.UUID("00000000-0000-0000-0001-000000000003"),
        "created_by": uuid.UUID("00000000-0000-0000-0000-000000000011"),
        "patient_code": "PT-003",
        "notes": None,
    },
    # dr.mitchell's cases
    {
        "id": uuid.UUID("00000000-0000-0000-0001-000000000004"),
        "created_by": uuid.UUID("00000000-0000-0000-0000-000000000012"),
        "patient_code": "PT-004",
        "notes": "Post-operative spinal follow-up, scheduled periodic check.",
    },
    {
        "id": uuid.UUID("00000000-0000-0000-0001-000000000005"),
        "created_by": uuid.UUID("00000000-0000-0000-0000-000000000012"),
        "patient_code": "PT-005",
        "notes": "Back injury sustained in a road traffic accident.",
    },
]


# ── Seeder ─────────────────────────────────────────────────────────────────────

async def seed_database() -> None:
    """Insert sample users and cases if they do not already exist."""
    async with AsyncSessionLocal() as db:
        await _seed_users(db)
        await _seed_cases(db)
        await db.commit()
    logger.info("seed: sample data ready")


async def _seed_users(db: AsyncSession) -> None:
    existing_ids = set(
        row[0]
        for row in (
            await db.execute(
                select(User.id).where(
                    User.id.in_([u["id"] for u in _USERS])
                )
            )
        ).all()
    )

    to_insert = [u for u in _USERS if u["id"] not in existing_ids]
    if not to_insert:
        logger.debug("seed: users already present, skipping")
        return

    for u in to_insert:
        db.add(
            User(
                id=u["id"],
                email=u["email"],
                full_name=u["full_name"],
                role=u["role"],
                hashed_password=_hash_password(u["password"]),
                is_active=True,
            )
        )

    logger.info("seed: inserted %d user(s): %s", len(to_insert), [u["email"] for u in to_insert])


async def _seed_cases(db: AsyncSession) -> None:
    existing_ids = set(
        row[0]
        for row in (
            await db.execute(
                select(Case.id).where(
                    Case.id.in_([c["id"] for c in _CASES])
                )
            )
        ).all()
    )

    to_insert = [c for c in _CASES if c["id"] not in existing_ids]
    if not to_insert:
        logger.debug("seed: cases already present, skipping")
        return

    for c in to_insert:
        db.add(
            Case(
                id=c["id"],
                created_by=c["created_by"],
                patient_code=c["patient_code"],
                notes=c["notes"],
            )
        )

    logger.info("seed: inserted %d case(s)", len(to_insert))
