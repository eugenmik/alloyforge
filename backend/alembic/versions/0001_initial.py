"""initial schema with pgvector

Revision ID: 0001_initial
Revises:
Create Date: 2026-04-25 23:00:00.000000

"""
from typing import Sequence, Union

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op


revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enable pgvector
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "elements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=4), nullable=False),
        sa.Column("name_en", sa.String(length=64), nullable=False),
        sa.Column("name_ru", sa.String(length=64), nullable=False),
        sa.Column("atomic_number", sa.Integer(), nullable=False),
        sa.Column("atomic_mass", sa.Float(), nullable=False),
        sa.Column("density_g_cm3", sa.Float(), nullable=False),
        sa.Column("melting_point_c", sa.Float(), nullable=False),
        sa.Column("md_ni", sa.Float(), nullable=False),
        sa.Column("bo_ni", sa.Float(), nullable=False),
        sa.Column("nv", sa.Float(), nullable=False),
        sa.Column("md_fe", sa.Float(), nullable=False),
        sa.Column("bo_fe", sa.Float(), nullable=False),
        sa.Column("is_gamma_former", sa.Boolean(), nullable=False),
        sa.Column("is_gamma_prime_former", sa.Boolean(), nullable=False),
        sa.Column("is_carbide_former", sa.Boolean(), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("current_price_usd_kg", sa.Float(), nullable=True),
        sa.Column("price_source", sa.String(length=64), nullable=True),
        sa.Column("price_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_elements_symbol", "elements", ["symbol"], unique=True)

    op.create_table(
        "alloys",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("designation", sa.String(length=64), nullable=False),
        sa.Column("alt_designations", sa.Text(), nullable=True),
        sa.Column("alloy_class", sa.String(length=32), nullable=False),
        sa.Column("manufacturing_method", sa.String(length=16), nullable=False),
        sa.Column("generation", sa.String(length=32), nullable=True),
        sa.Column("composition_wt", sa.JSON(), nullable=False),
        sa.Column("service_temp_max_c", sa.Float(), nullable=True),
        sa.Column("density_g_cm3", sa.Float(), nullable=True),
        sa.Column("reference_source", sa.String(length=256), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("md_gamma", sa.Float(), nullable=True),
        sa.Column("bo_gamma", sa.Float(), nullable=True),
        sa.Column("nv_gamma", sa.Float(), nullable=True),
        sa.Column("gamma_prime_volume_fraction", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_alloys_designation", "alloys", ["designation"], unique=True)
    op.create_index("ix_alloys_alloy_class", "alloys", ["alloy_class"])
    op.create_index("ix_alloys_manufacturing_method", "alloys", ["manufacturing_method"])

    op.create_table(
        "alloy_properties",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("alloy_id", sa.Integer(), nullable=False),
        sa.Column("property_type", sa.String(length=32), nullable=False),
        sa.Column("temperature_c", sa.Float(), nullable=True),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=16), nullable=False),
        sa.Column("condition_notes", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(["alloy_id"], ["alloys.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_alloy_properties_alloy_id", "alloy_properties", ["alloy_id"])
    op.create_index("ix_alloy_properties_property_type", "alloy_properties", ["property_type"])

    op.create_table(
        "books",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("title_en", sa.String(length=256), nullable=True),
        sa.Column("title_ru", sa.String(length=256), nullable=True),
        sa.Column("authors", sa.String(length=256), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("topic_tags", sa.JSON(), nullable=True),
        sa.Column("ingested_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=False),
        sa.Column("page_num", sa.Integer(), nullable=True),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(dim=1024), nullable=True),
        sa.Column("chunk_metadata", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_chunks_book_id", "document_chunks", ["book_id"])

    # IVFFlat index for fast approximate nearest neighbour search.
    # NOTE: must be created AFTER some rows are inserted for `lists` to be meaningful.
    # We skip creating it here — the ingestion script creates it after loading data.

    op.create_table(
        "calculation_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_params", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("phacomp_passed", sa.Boolean(), nullable=True),
        sa.Column("cost_usd_kg", sa.Float(), nullable=True),
        sa.Column("recommended_alloy_id", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["recommended_alloy_id"], ["alloys.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("calculation_history")
    op.drop_table("document_chunks")
    op.drop_table("books")
    op.drop_table("alloy_properties")
    op.drop_table("alloys")
    op.drop_table("elements")
    op.execute("DROP EXTENSION IF EXISTS vector")
