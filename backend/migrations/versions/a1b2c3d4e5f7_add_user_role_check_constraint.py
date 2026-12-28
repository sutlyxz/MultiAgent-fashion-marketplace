"""add user role check constraint and server default

Revision ID: a1b2c3d4e5f7
Revises: f5a2b3c4d5e6
Create Date: 2026-12-28 15:40:00.000000+00:00

RBAC Phase 1 — Admin Role Support:
1. Preflight check: Validates all existing rows in ``users`` have a valid role
   in ('buyer', 'seller', 'admin'). Aborts without DDL changes if unexpected
   values are found.
2. Sets ``server_default='buyer'`` on ``users.role``.
3. Adds CHECK constraint ``ck_users_role_valid`` enforcing
   ``role IN ('buyer', 'seller', 'admin')``.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f7'
down_revision: Union[str, None] = 'f5a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Preflight check: ensure no existing user rows have unexpected role values
    invalid_roles = conn.execute(
        sa.text(
            "SELECT DISTINCT role FROM users "
            "WHERE role NOT IN ('buyer', 'seller', 'admin') OR role IS NULL"
        )
    ).fetchall()
    if invalid_roles:
        found = ", ".join(repr(row[0]) for row in invalid_roles)
        raise RuntimeError(
            f"Migration aborted by Preflight Check: Unexpected users.role values found: {found}. "
            "Expected only ('buyer', 'seller', 'admin')."
        )

    # 2. Add server_default='buyer' and CHECK constraint ck_users_role_valid
    with op.batch_alter_table('users') as batch_op:
        batch_op.alter_column(
            'role',
            existing_type=sa.String(length=20),
            nullable=False,
            server_default='buyer',
        )
        batch_op.create_check_constraint(
            'ck_users_role_valid',
            "role IN ('buyer', 'seller', 'admin')",
        )


def downgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_constraint('ck_users_role_valid', type_='check')
        batch_op.alter_column(
            'role',
            existing_type=sa.String(length=20),
            nullable=False,
            server_default=None,
        )
