"""SQLAlchemy ORM models for AlloyForge database."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.sql import func


# Embedding dimension for bge-m3 model
EMBEDDING_DIM = 1024


class Base(DeclarativeBase):
    pass


class Element(Base):
    """Periodic table element with PHACOMP parameters."""

    __tablename__ = "elements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(4), unique=True, index=True)
    name_en: Mapped[str] = mapped_column(String(64))
    name_ru: Mapped[str] = mapped_column(String(64))
    atomic_number: Mapped[int] = mapped_column(Integer)
    atomic_mass: Mapped[float] = mapped_column(Float)
    density_g_cm3: Mapped[float] = mapped_column(Float)
    melting_point_c: Mapped[float] = mapped_column(Float)

    # PHACOMP parameters
    md_ni: Mapped[float] = mapped_column(Float, default=0.0)
    bo_ni: Mapped[float] = mapped_column(Float, default=0.0)
    nv: Mapped[float] = mapped_column(Float, default=0.0)
    md_fe: Mapped[float] = mapped_column(Float, default=0.0)
    bo_fe: Mapped[float] = mapped_column(Float, default=0.0)

    # Role flags
    is_gamma_former: Mapped[bool] = mapped_column(Boolean, default=False)
    is_gamma_prime_former: Mapped[bool] = mapped_column(Boolean, default=False)
    is_carbide_former: Mapped[bool] = mapped_column(Boolean, default=False)
    role: Mapped[str] = mapped_column(String(64))
    notes: Mapped[Optional[str]] = mapped_column(Text)

    # Pricing (admin-editable)
    current_price_usd_kg: Mapped[Optional[float]] = mapped_column(Float)
    price_source: Mapped[Optional[str]] = mapped_column(String(64))
    price_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class Alloy(Base):
    """Reference alloy from literature (CMSX-4, ЖС6У, IN718, etc.)."""

    __tablename__ = "alloys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    designation: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    alt_designations: Mapped[Optional[str]] = mapped_column(Text)  # comma-separated
    alloy_class: Mapped[str] = mapped_column(String(32), index=True)
    manufacturing_method: Mapped[str] = mapped_column(String(16), index=True)
    generation: Mapped[Optional[str]] = mapped_column(String(32))

    # Composition stored as JSON: {"Cr": 6.5, "Co": 9.0, ...}
    composition_wt: Mapped[dict] = mapped_column(JSON)

    # Service properties
    service_temp_max_c: Mapped[Optional[float]] = mapped_column(Float)
    density_g_cm3: Mapped[Optional[float]] = mapped_column(Float)
    creep_strength_100h_mpa: Mapped[Optional[float]] = mapped_column(Float)
    # Casting/manufacturing technology fields (computed by technology_advisor)
    solidus_c: Mapped[Optional[float]] = mapped_column(Float)
    liquidus_c: Mapped[Optional[float]] = mapped_column(Float)
    fluidity_score: Mapped[Optional[int]] = mapped_column(Integer)  # 1-5

    reference_source: Mapped[Optional[str]] = mapped_column(String(256))
    notes: Mapped[Optional[str]] = mapped_column(Text)

    # Pre-computed PHACOMP values (refreshed when composition changes)
    md_gamma: Mapped[Optional[float]] = mapped_column(Float)
    bo_gamma: Mapped[Optional[float]] = mapped_column(Float)
    nv_gamma: Mapped[Optional[float]] = mapped_column(Float)
    gamma_prime_volume_fraction: Mapped[Optional[float]] = mapped_column(Float)

    # User-created alloys vs curated reference DB
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_imported: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_heat_resistant: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_by_user: Mapped[Optional[str]] = mapped_column(String(64))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    properties: Mapped[list["AlloyProperty"]] = relationship(
        back_populates="alloy", cascade="all, delete-orphan"
    )


class AlloyProperty(Base):
    """Temperature-dependent mechanical/physical property of an alloy."""

    __tablename__ = "alloy_properties"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alloy_id: Mapped[int] = mapped_column(ForeignKey("alloys.id"), index=True)
    property_type: Mapped[str] = mapped_column(String(32), index=True)
    # e.g.: yield_strength, uts, creep_rupture, thermal_expansion, ...
    temperature_c: Mapped[Optional[float]] = mapped_column(Float)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(16))
    condition_notes: Mapped[Optional[str]] = mapped_column(Text)
    source: Mapped[Optional[str]] = mapped_column(String(128))

    alloy: Mapped[Alloy] = relationship(back_populates="properties")


class Book(Base):
    """A book in the knowledge base (Reed, Sims, Khimushin etc.)."""

    __tablename__ = "books"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_path: Mapped[str] = mapped_column(String(512))
    title_en: Mapped[Optional[str]] = mapped_column(String(256))
    title_ru: Mapped[Optional[str]] = mapped_column(String(256))
    authors: Mapped[Optional[str]] = mapped_column(String(256))
    year: Mapped[Optional[int]] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(8), default="en")
    page_count: Mapped[Optional[int]] = mapped_column(Integer)
    topic_tags: Mapped[Optional[dict]] = mapped_column(JSON)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="book", cascade="all, delete-orphan"
    )


class DocumentChunk(Base):
    """A chunk of text from a book, used for RAG retrieval."""

    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id"), index=True)
    page_num: Mapped[Optional[int]] = mapped_column(Integer)
    chunk_index: Mapped[int] = mapped_column(Integer)
    chunk_text: Mapped[str] = mapped_column(Text)

    # 1024-dim vector for bge-m3 embeddings
    embedding: Mapped[Optional[list[float]]] = mapped_column(Vector(EMBEDDING_DIM))

    chunk_metadata: Mapped[Optional[dict]] = mapped_column(JSON)

    book: Mapped[Book] = relationship(back_populates="chunks")


class CalculationHistory(Base):
    """History of design queries and recommendations."""

    __tablename__ = "calculation_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_params: Mapped[dict] = mapped_column(JSON)
    result: Mapped[Optional[dict]] = mapped_column(JSON)
    phacomp_passed: Mapped[Optional[bool]] = mapped_column(Boolean)
    cost_usd_kg: Mapped[Optional[float]] = mapped_column(Float)
    recommended_alloy_id: Mapped[Optional[int]] = mapped_column(ForeignKey("alloys.id"))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class User(Base):
    """User account for login-protected access.

    Accounts are created via the CLI script `scripts/create_user.py` —
    there's no self-service registration on the website.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # bcrypt hash; never the plain password
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[Optional[str]] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="user")  # 'user' or 'admin'
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
