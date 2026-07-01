"""
app/models/__init__.py

Import every model here so Alembic's env.py (which imports this module)
can detect all table definitions during `alembic revision --autogenerate`.
"""

from app.models.audit_log import AuditLog  # noqa: F401
from app.models.case import Case  # noqa: F401
from app.models.inference_run import InferenceRun  # noqa: F401
from app.models.refresh_token import RefreshToken  # noqa: F401
from app.models.trial_feedback import TrialFeedback  # noqa: F401
from app.models.upload import Upload  # noqa: F401
from app.models.user import User  # noqa: F401

__all__ = ["User", "RefreshToken", "Case", "Upload", "InferenceRun", "AuditLog", "TrialFeedback"]
