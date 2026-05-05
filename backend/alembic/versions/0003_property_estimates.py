"""Add property estimation fields (creep strength, solidus, liquidus, fluidity)

Revision ID: 0003_property_estimates
Revises: 0002_custom_alloys
Create Date: 2025-04-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_property_estimates"
down_revision: Union[str, None] = "0002_custom_alloys"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("alloys", sa.Column(
        "creep_strength_100h_mpa", sa.Float(), nullable=True
    ))
    op.add_column("alloys", sa.Column(
        "solidus_c", sa.Float(), nullable=True
    ))
    op.add_column("alloys", sa.Column(
        "liquidus_c", sa.Float(), nullable=True
    ))
    op.add_column("alloys", sa.Column(
        "fluidity_score", sa.Integer(), nullable=True
    ))


def downgrade() -> None:
    op.drop_column("alloys", "fluidity_score")
    op.drop_column("alloys", "liquidus_c")
    op.drop_column("alloys", "solidus_c")
    op.drop_column("alloys", "creep_strength_100h_mpa")
