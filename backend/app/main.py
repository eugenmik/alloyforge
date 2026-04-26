"""FastAPI main application."""

from __future__ import annotations

from contextlib import asynccontextmanager
from time import perf_counter
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AlloyOut,
    CompositionInput,
    CostResponse,
    DesignRequirements,
    ElementOut,
    ElementPriceUpdate,
    PhacompResponse,
    RagQuery,
    RagResponse,
    RecommendationResponse,
)
from app.core.config import settings
from app.cost.calculator import calculate_cost
from app.db.models import Alloy, Element
from app.db.session import get_session_dep
from app.phacomp import (
    Composition,
    calculate_phacomp,
)
from app.services.elements_service import load_elements_from_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """App startup/shutdown hooks."""
    # Eagerly init the embedding model in the background so first /rag query is fast.
    # Lazy-loaded inside rag service so we don't fail if model isn't installed.
    yield


app = FastAPI(
    title="AlloyForge API",
    description="Heat-resistant alloy design assistant — PHACOMP, RAG, cost analysis.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Health ──────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "app": settings.app_name}


# ─── Elements ────────────────────────────────────────────────────────────

@app.get(f"{settings.api_prefix}/elements", response_model=list[ElementOut])
async def list_elements(session: AsyncSession = Depends(get_session_dep)):
    result = await session.execute(select(Element).order_by(Element.atomic_number))
    return list(result.scalars().all())


@app.get(f"{settings.api_prefix}/elements/{{symbol}}", response_model=ElementOut)
async def get_element(symbol: str, session: AsyncSession = Depends(get_session_dep)):
    result = await session.execute(select(Element).where(Element.symbol == symbol))
    el = result.scalar_one_or_none()
    if not el:
        raise HTTPException(404, f"Element {symbol} not found")
    return el


@app.post(f"{settings.api_prefix}/elements/price")
async def update_element_price(
    update: ElementPriceUpdate, session: AsyncSession = Depends(get_session_dep)
):
    """Manually update element price (admin operation)."""
    from datetime import datetime, timezone

    result = await session.execute(select(Element).where(Element.symbol == update.symbol))
    el = result.scalar_one_or_none()
    if not el:
        raise HTTPException(404, f"Element {update.symbol} not found")
    el.current_price_usd_kg = update.price_usd_kg
    el.price_source = update.source or "manual"
    el.price_updated_at = datetime.now(timezone.utc)
    await session.commit()
    return {"status": "updated", "symbol": el.symbol, "price": el.current_price_usd_kg}


# ─── Alloys ──────────────────────────────────────────────────────────────

@app.get(f"{settings.api_prefix}/alloys", response_model=list[AlloyOut])
async def list_alloys(
    alloy_class: Optional[str] = Query(None),
    manufacturing_method: Optional[str] = Query(None),
    generation: Optional[str] = Query(None),
    min_temp_c: Optional[float] = Query(None),
    max_temp_c: Optional[float] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(100, le=500),
    session: AsyncSession = Depends(get_session_dep),
):
    stmt = select(Alloy)
    if alloy_class:
        stmt = stmt.where(Alloy.alloy_class == alloy_class)
    if manufacturing_method:
        stmt = stmt.where(Alloy.manufacturing_method == manufacturing_method)
    if generation:
        stmt = stmt.where(Alloy.generation == generation)
    if min_temp_c is not None:
        stmt = stmt.where(Alloy.service_temp_max_c >= min_temp_c)
    if max_temp_c is not None:
        stmt = stmt.where(Alloy.service_temp_max_c <= max_temp_c)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(
                Alloy.designation.ilike(like),
                Alloy.alt_designations.ilike(like),
                Alloy.notes.ilike(like),
            )
        )
    stmt = stmt.limit(limit).order_by(Alloy.designation)
    result = await session.execute(stmt)
    return list(result.scalars().all())


@app.get(f"{settings.api_prefix}/alloys/{{alloy_id}}", response_model=AlloyOut)
async def get_alloy(alloy_id: int, session: AsyncSession = Depends(get_session_dep)):
    result = await session.execute(select(Alloy).where(Alloy.id == alloy_id))
    a = result.scalar_one_or_none()
    if not a:
        raise HTTPException(404, "Alloy not found")
    return a


# ─── PHACOMP ─────────────────────────────────────────────────────────────

@app.post(f"{settings.api_prefix}/phacomp/check", response_model=PhacompResponse)
async def phacomp_check(
    payload: CompositionInput, session: AsyncSession = Depends(get_session_dep)
):
    """Run PHACOMP / Md / Bo / Nv check on a candidate composition."""
    elements = await load_elements_from_db(session)
    if not elements:
        # Fallback to default CSV if DB is empty
        from app.phacomp import default_elements
        elements = default_elements()

    composition = Composition.from_wt_dict(payload.composition_wt, base=payload.base)
    result = calculate_phacomp(composition, elements)

    return PhacompResponse(
        md_gamma=result.Md_gamma,
        bo_gamma=result.Bo_gamma,
        nv_gamma=result.Nv_gamma,
        tcp_risk=result.tcp_risk.value,
        sigma_risk=result.sigma_risk.value,
        confidence=result.confidence.value,
        rationale=result.rationale,
        warnings=result.warnings,
        gamma_prime_volume_fraction=result.gamma_prime_volume_fraction,
        estimated_density_g_cm3=result.estimated_density_g_cm3,
        avg_atomic_mass=result.avg_atomic_mass,
        gamma_matrix_wt=result.gamma_matrix_wt,
        gamma_matrix_at=result.gamma_matrix_at,
        gamma_prime_wt=result.gamma_prime_wt,
        carbides_wt=result.carbides_wt,
        borides_wt=result.borides_wt,
        overall_composition_wt=result.overall_composition_wt,
    )


# ─── Cost ────────────────────────────────────────────────────────────────

@app.post(f"{settings.api_prefix}/cost/calculate", response_model=CostResponse)
async def cost_calculate(
    payload: CompositionInput, session: AsyncSession = Depends(get_session_dep)
):
    return await calculate_cost(session, payload.composition_wt, payload.base)


# ─── Recommendation ──────────────────────────────────────────────────────

@app.post(f"{settings.api_prefix}/recommend", response_model=RecommendationResponse)
async def recommend(
    requirements: DesignRequirements, session: AsyncSession = Depends(get_session_dep)
):
    """Recommend 3-5 alloys matching the given requirements."""
    from app.services.recommender import recommend_alloys

    return await recommend_alloys(session, requirements)


# ─── RAG ─────────────────────────────────────────────────────────────────

@app.post(f"{settings.api_prefix}/rag/query", response_model=RagResponse)
async def rag_query(
    payload: RagQuery, session: AsyncSession = Depends(get_session_dep)
):
    """Query the RAG knowledge base."""
    from app.rag.service import answer_query

    start = perf_counter()
    answer, sources = await answer_query(
        session, payload.query, top_k=payload.top_k, filter_book_ids=payload.filter_book_ids
    )
    elapsed_ms = int((perf_counter() - start) * 1000)
    return RagResponse(answer=answer, sources=sources, query=payload.query, elapsed_ms=elapsed_ms)


# ─── Stats ───────────────────────────────────────────────────────────────

@app.get(f"{settings.api_prefix}/stats")
async def get_stats(session: AsyncSession = Depends(get_session_dep)):
    """Top-level dashboard stats."""
    from sqlalchemy import func as sa_func

    n_alloys = (await session.execute(select(sa_func.count(Alloy.id)))).scalar_one()
    n_elements = (await session.execute(select(sa_func.count(Element.id)))).scalar_one()
    from app.db.models import Book, DocumentChunk
    n_books = (await session.execute(select(sa_func.count(Book.id)))).scalar_one()
    n_chunks = (await session.execute(select(sa_func.count(DocumentChunk.id)))).scalar_one()

    return {
        "alloys": n_alloys,
        "elements": n_elements,
        "books": n_books,
        "rag_chunks": n_chunks,
    }
