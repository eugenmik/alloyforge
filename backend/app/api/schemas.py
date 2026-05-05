"""Pydantic schemas for FastAPI endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


# ─── Element ─────────────────────────────────────────────────────────────────

class ElementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    symbol: str
    name_en: str
    name_ru: str
    atomic_number: int
    atomic_mass: float
    density_g_cm3: float
    melting_point_c: float
    md_ni: float
    bo_ni: float
    nv: float
    role: str
    notes: Optional[str] = None
    current_price_usd_kg: Optional[float] = None


class ElementPriceUpdate(BaseModel):
    symbol: str
    price_usd_kg: float = Field(gt=0)
    source: Optional[str] = None


# ─── Alloy ───────────────────────────────────────────────────────────────────

class AlloyBase(BaseModel):
    designation: str
    alloy_class: str
    manufacturing_method: str
    composition_wt: dict[str, float]


class AlloyCustomCreate(BaseModel):
    """Body for creating a user-defined alloy from the Composition Checker."""
    designation: str = Field(min_length=1, max_length=64)
    composition_wt: dict[str, float]
    base: str = "Ni"
    alloy_class: str = "Ni-base"
    manufacturing_method: str = "EQ"
    generation: Optional[str] = None
    notes: Optional[str] = None
    created_by_user: Optional[str] = None


class AlloyOut(AlloyBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alt_designations: Optional[str] = None
    generation: Optional[str] = None
    service_temp_max_c: Optional[float] = None
    density_g_cm3: Optional[float] = None
    creep_strength_100h_mpa: Optional[float] = None
    solidus_c: Optional[float] = None
    liquidus_c: Optional[float] = None
    fluidity_score: Optional[int] = None
    reference_source: Optional[str] = None
    notes: Optional[str] = None
    md_gamma: Optional[float] = None
    bo_gamma: Optional[float] = None
    nv_gamma: Optional[float] = None
    gamma_prime_volume_fraction: Optional[float] = None
    is_custom: bool = False
    is_imported: bool = False
    is_heat_resistant: bool = True
    created_by_user: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# ─── PHACOMP ────────────────────────────────────────────────────────────────

class CompositionInput(BaseModel):
    """Composition in weight percent.

    Values < 0.001 wt% will be ignored.
    Base element (Ni / Co / Fe) auto-fills the balance to 100 wt%.
    """
    composition_wt: dict[str, float] = Field(
        description="Element symbol → weight percent",
        examples=[{"Cr": 6.5, "Co": 9.0, "Mo": 0.6, "W": 6.0,
                   "Re": 3.0, "Ta": 6.5, "Al": 5.6, "Ti": 1.0, "Hf": 0.1}],
    )
    base: str = Field(default="Ni", description="Base element: Ni, Co, or Fe")


class PropertyEstimatesOut(BaseModel):
    """Engineering property estimates from regression model."""
    max_service_temperature_c: float
    max_service_temperature_uncertainty_c: float
    creep_strength_100h_mpa: Optional[float]
    creep_strength_uncertainty_pct: float
    castability_score: int
    castability_explanation: str
    recommended_manufacturing: str
    manufacturing_explanation: str
    long_term_stability: str
    long_term_stability_score: int


class PhacompResponse(BaseModel):
    md_gamma: float
    bo_gamma: float
    nv_gamma: float
    tcp_risk: str
    sigma_risk: str
    confidence: str
    rationale: list[str]
    warnings: list[str]
    gamma_prime_volume_fraction: float
    estimated_density_g_cm3: float
    avg_atomic_mass: float
    gamma_matrix_wt: dict[str, float]
    gamma_matrix_at: dict[str, float]
    gamma_prime_wt: dict[str, float]
    carbides_wt: dict[str, float]
    borides_wt: dict[str, float]
    overall_composition_wt: dict[str, float]
    # New: property estimates
    properties: Optional[PropertyEstimatesOut] = None


# ─── Recommendation ─────────────────────────────────────────────────────────

class DesignRequirements(BaseModel):
    """User design constraints for the recommender."""

    service_temperature_c: float = Field(
        ge=400, le=1300, description="Required service temperature (°C)"
    )
    target_strength_mpa: Optional[float] = Field(
        default=None, ge=0, description="Required creep rupture / yield strength (MPa)"
    )
    manufacturing_method: Optional[str] = Field(
        default=None, description="SC / DS / EQ / Wrought / any"
    )
    max_cost_usd_kg: Optional[float] = Field(
        default=None, ge=0, description="Maximum acceptable cost ($/kg)"
    )
    alloy_class: Optional[str] = Field(
        default=None, description="Preferred alloy family or 'any'"
    )
    notes: Optional[str] = Field(
        default=None, description="Free-text additional context"
    )


class RecommendedAlloy(BaseModel):
    """One candidate alloy in the recommendation list."""
    alloy: AlloyOut
    score: float
    pros: list[str]
    cons: list[str]
    estimated_cost_usd_kg: Optional[float] = None
    phacomp: Optional[PhacompResponse] = None


class RecommendationResponse(BaseModel):
    candidates: list[RecommendedAlloy]
    requirements: DesignRequirements
    llm_summary: Optional[str] = None
    sources: list[dict[str, Any]] = []


# ─── RAG ───────────────────────────────────────────────────────────────────

class RagQuery(BaseModel):
    query: str = Field(min_length=3)
    top_k: int = Field(default=8, ge=1, le=20)
    filter_book_ids: Optional[list[int]] = None


class RagSource(BaseModel):
    book_id: int
    book_title: Optional[str] = None
    page_num: Optional[int] = None
    chunk_text: str
    score: float


class RagResponse(BaseModel):
    answer: str
    sources: list[RagSource]
    query: str
    elapsed_ms: int


# ─── Cost ──────────────────────────────────────────────────────────────────

class CostBreakdownItem(BaseModel):
    symbol: str
    weight_pct: float
    price_usd_kg: float
    cost_per_kg_alloy: float


class CostResponse(BaseModel):
    total_cost_usd_kg: float
    breakdown: list[CostBreakdownItem]
    missing_prices: list[str] = []
    composition_wt: dict[str, float]


# ─── Materials text DB import ───────────────────────────────────────────────

class MaterialImportStatus(BaseModel):
    """Status of materials text DB import."""
    total_materials_in_text: int
    rag_chunks_added: int
    structured_alloys_added: int
    skipped_existing: int
    errors: list[str]


# ─── CALPHAD ────────────────────────────────────────────────────────────

class CalphadEquilibriumRequest(BaseModel):
    """Request for a single CALPHAD equilibrium calculation."""
    composition_wt: dict[str, float]
    temperature_c: float = Field(ge=400, le=2000)
    base: str = "Ni"


class CalphadPhaseDiagramRequest(BaseModel):
    """Request for phase fractions across a temperature range."""
    composition_wt: dict[str, float]
    t_min_c: float = Field(default=600, ge=400, le=1800)
    t_max_c: float = Field(default=1500, ge=500, le=2000)
    n_points: int = Field(default=12, ge=5, le=30)
    base: str = "Ni"


class CalphadPseudoBinaryRequest(BaseModel):
    """Request for pseudo-binary phase diagram (vary one element)."""
    composition_wt: dict[str, float]
    varied_element: str = Field(..., description="Element symbol, e.g. 'Cr'")
    pct_min: float = Field(default=0, ge=0, le=50)
    pct_max: float = Field(default=20, ge=0.1, le=50)
    temperature_c: float = Field(default=1100, ge=400, le=2000)
    n_points: int = Field(default=12, ge=5, le=30)
    base: str = "Ni"


class CalphadCharacteristicTempsRequest(BaseModel):
    """Request for solidus/liquidus/γ' solvus auto-detection."""
    composition_wt: dict[str, float]
    base: str = "Ni"
    t_min_c: float = Field(default=1000, ge=400, le=1800)
    t_max_c: float = Field(default=1500, ge=500, le=2000)
    n_points: int = Field(default=15, ge=5, le=30)


class TechnologyAdviceRequest(BaseModel):
    """Request for AI-generated melting/casting technology advice."""
    designation: str
    composition_wt: dict[str, float]
    properties: Optional[dict] = None
    use_calphad: bool = False  # opt-in; adds 30-60s but more accurate solidus/liquidus
