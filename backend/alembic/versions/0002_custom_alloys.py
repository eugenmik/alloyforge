"""add custom alloy fields

Revision ID: 0002_custom_alloys
Revises: 0001_initial
Create Date: 2026-04-26 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0002_custom_alloys"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("alloys", sa.Column(
        "is_custom", sa.Boolean(), nullable=False, server_default="false"
    ))
    op.add_column("alloys", sa.Column(
        "is_imported", sa.Boolean(), nullable=False, server_default="false"
    ))
    op.add_column("alloys", sa.Column(
        "is_heat_resistant", sa.Boolean(), nullable=False, server_default="true"
    ))
    op.add_column("alloys", sa.Column(
        "created_by_user", sa.String(length=64), nullable=True
    ))
    op.create_index("ix_alloys_is_custom", "alloys", ["is_custom"])
    op.create_index("ix_alloys_is_imported", "alloys", ["is_imported"])


def downgrade() -> None:
    op.drop_index("ix_alloys_is_imported", "alloys")
    op.drop_index("ix_alloys_is_custom", "alloys")
    op.drop_column("alloys", "created_by_user")
    op.drop_column("alloys", "is_heat_resistant")
    op.drop_column("alloys", "is_imported")
    op.drop_column("alloys", "is_custom")
