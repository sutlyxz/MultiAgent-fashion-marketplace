"""Idempotent admin account bootstrap script for PostgreSQL.

Reads ADMIN_EMAIL, ADMIN_PASSWORD, and optional ADMIN_NAME from environment
variables. Never hardcodes credentials.

Usage:
    python backend/scripts/seed_admin.py
"""

from datetime import datetime, timezone
import os
import sys
from typing import Optional
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

# Ensure backend directory is in sys.path so app.* imports resolve
BACKEND_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.auth import hash_password
from app.db_connection import _configured_session_factory
from app.models import User


class AdminSeedConflictError(RuntimeError):
    """Raised when ADMIN_EMAIL already belongs to a non-admin account."""


def seed_admin(
    session: Session,
    email: str,
    password: str,
    name: Optional[str] = None,
) -> str:
    """Create the initial admin user idempotently.

    Returns:
        "created" if a new admin user was inserted.
        "skipped" if an admin user with the same email already exists.

    Raises:
        ValueError: if email or password is empty after stripping.
        AdminSeedConflictError: if email already exists with a non-admin role.
    """
    clean_email = email.strip()
    if not clean_email:
        raise ValueError("ADMIN_EMAIL must not be empty.")
    if not password or not password.strip():
        raise ValueError("ADMIN_PASSWORD must not be empty.")
    clean_name = name.strip() if name and name.strip() else None

    existing = session.scalar(
        select(User).where(func.lower(User.email) == clean_email.lower())
    )
    if existing is not None:
        if existing.role == "admin":
            return "skipped"
        raise AdminSeedConflictError(
            f"Conflict: account '{clean_email}' already exists with non-admin role "
            f"'{existing.role}'. Refusing to promote automatically."
        )

    now = datetime.now(timezone.utc)
    admin_user = User(
        id=str(uuid.uuid4()),
        email=clean_email,
        password_hash=hash_password(password),
        role="admin",
        name=clean_name,
        store_name=None,
        created_at=now,
        updated_at=now,
    )
    session.add(admin_user)
    session.commit()
    return "created"


def main() -> int:
    """Load credentials from environment and run admin bootstrap."""
    admin_email = os.getenv("ADMIN_EMAIL", "").strip()
    admin_password = os.getenv("ADMIN_PASSWORD", "")
    admin_name = os.getenv("ADMIN_NAME", "").strip() or None

    if not admin_email:
        print("Error: ADMIN_EMAIL environment variable is required.", file=sys.stderr)
        return 1
    if not admin_password or not admin_password.strip():
        print("Error: ADMIN_PASSWORD environment variable is required.", file=sys.stderr)
        return 1

    session_factory = _configured_session_factory()
    with session_factory() as session:
        try:
            result = seed_admin(
                session=session,
                email=admin_email,
                password=admin_password,
                name=admin_name,
            )
        except AdminSeedConflictError as exc:
            session.rollback()
            print(f"Warning: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            session.rollback()
            print(f"Error: Admin bootstrap failed: {exc}", file=sys.stderr)
            return 1

    if result == "created":
        print(f"Admin account created successfully for {admin_email}.")
    else:
        print(f"Admin account already exists for {admin_email}; skipping.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
