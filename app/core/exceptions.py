"""
app/core/exceptions.py

Helpers that raise HTTPException with a consistent JSON body:
    {"message": "...", "error_code": "..."}

Usage:
    from app.core.exceptions import not_found, forbidden, bad_request

    raise not_found("Case")
    raise forbidden("Insufficient permissions")
    raise bad_request("Invalid file type", error_code="INVALID_FILE_TYPE")
"""

from fastapi import HTTPException, status


def _exc(status_code: int, message: str, error_code: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"message": message, "error_code": error_code},
    )


def unauthorized(detail: str, error_code: str = "UNAUTHORIZED") -> HTTPException:
    return _exc(status.HTTP_401_UNAUTHORIZED, detail, error_code)


def not_found(resource: str) -> HTTPException:
    return _exc(status.HTTP_404_NOT_FOUND, f"{resource} not found.", "NOT_FOUND")


def forbidden(detail: str = "Access denied.") -> HTTPException:
    return _exc(status.HTTP_403_FORBIDDEN, detail, "FORBIDDEN")


def bad_request(detail: str, error_code: str = "BAD_REQUEST") -> HTTPException:
    return _exc(status.HTTP_400_BAD_REQUEST, detail, error_code)


def unprocessable(detail: str, error_code: str = "UNPROCESSABLE") -> HTTPException:
    return _exc(status.HTTP_422_UNPROCESSABLE_ENTITY, detail, error_code)


def conflict(detail: str, error_code: str = "CONFLICT") -> HTTPException:
    return _exc(status.HTTP_409_CONFLICT, detail, error_code)

def bad_gateway(detail: str, error_code: str = "BAD_GATEWAY") -> HTTPException:
    return _exc(status.HTTP_502_BAD_GATEWAY, detail, error_code)