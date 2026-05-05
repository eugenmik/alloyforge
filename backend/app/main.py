"""FastAPI main application."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AlloyCustomCreate,
    AlloyOut,
    CalphadCharacteristicTempsRequest,
    CalphadEquilibriumRequest,
    CalphadPhaseDiagramRequest,
    CalphadPseudoBinaryRequest,
    CompositionInput,
    CostResponse,
    DesignRequirements,
    ElementOut,
    ElementPriceUpdate,
    PhacompResponse,
    PropertyEstimatesOut,
    RagQuery,
    RagResponse,
    RecommendationResponse,
    TechnologyAdviceRequest,
)
from app.core.config import settings
from app.cost.calculator import calculate_cost
from app.db.models import Alloy, Element
from app.db.session import get_session_dep
from app.phacomp import (
    Composition,
    calculate_phacomp,
)
from app.properties.estimator import estimate_all_properties
from app.services.elements_service import load_elements_from_db


logger = logging.getLogger("alloyforge")
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(
    title="AlloyForge API",
    description="Metal & alloy design assistant — PHACOMP, RAG, CALPHAD, cost analysis.",
    version="0.9.0",
    lifespan=lifespan,
)

# ─── CORS (now env-driven) ─────────────────────────────────────────────
import os
_allowed_origins_raw = os.environ.get(
    "ALLOWED_ORIGINS",
    "http://localhost:8080,http://localhost:8000",
).strip()
_allowed_origins = [o.strip() for o in _allowed_origins_raw.split(",") if o.strip()]
logger.info(f"CORS allowed origins: {_allowed_origins}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Auth middleware ─────────────────────────────────────────────────
# All /api/* routes require a valid JWT, except those listed in PUBLIC_PATHS.
# Token is read from Authorization: Bearer header OR auth_token cookie.

PUBLIC_PATHS = {
    "/health",
    "/",
    "/docs",
    "/redoc",
    "/openapi.json",
    f"{settings.api_prefix}/auth/login",
    f"{settings.api_prefix}/auth/logout",
}


@app.middleware("http")
async def auth_middleware(request, call_next):
    """Require valid JWT for all /api/* routes except PUBLIC_PATHS."""
    path = request.url.path

    # Public paths bypass auth entirely
    if path in PUBLIC_PATHS or path.startswith("/docs") or path.startswith("/redoc"):
        return await call_next(request)

    # Only protect /api/* — let static and other paths through
    if not path.startswith(settings.api_prefix):
        return await call_next(request)

    # Extract token (header preferred, cookie fallback)
    from fastapi.responses import JSONResponse
    from app.auth.core import decode_access_token

    token = None
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = request.cookies.get("auth_token")

    if not token:
        return JSONResponse(
            status_code=401,
            content={"detail": "Authentication required"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token)
    if not payload:
        return JSONResponse(
            status_code=401,
            content={"detail": "Invalid or expired token"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Attach user info to request state for downstream handlers
    request.state.user_id = int(payload.get("sub", 0))
    request.state.user_email = payload.get("email", "")
    request.state.user_role = payload.get("role", "user")
    return await call_next(request)


# ─── Health (public) ────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "app": settings.app_name, "version": "0.9.0"}


# ─── Authentication endpoints (public for login, protected for rest) ─

class LoginRequest(BaseModel):
    email: str
    password: str


@app.post(f"{settings.api_prefix}/auth/login")
async def auth_login(payload: LoginRequest):
    """Authenticate with email + password. Returns JWT and sets cookie."""
    from fastapi.responses import JSONResponse
    from app.auth.core import verify_password, create_access_token, JWT_EXPIRY_HOURS
    from app.db.models import User
    from sqlalchemy import select as sa_select
    from app.db.session import AsyncSessionLocal
    from datetime import datetime, timezone

    email = payload.email.lower().strip()

    async with AsyncSessionLocal() as session:
        result = await session.execute(sa_select(User).where(User.email == email))
        user = result.scalar_one_or_none()

        if not user or not verify_password(payload.password, user.password_hash):
            # Same generic message for missing user and wrong password
            # (don't leak whether email exists)
            raise HTTPException(
                status_code=401,
                detail="Invalid email or password",
            )

        if not user.is_active:
            raise HTTPException(status_code=403, detail="Account is deactivated")

        # Update last login
        user.last_login_at = datetime.now(timezone.utc)
        await session.commit()

        token = create_access_token(user.id, user.email, user.role)

    response = JSONResponse(content={
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
        },
    })
    # Also set HttpOnly cookie for browser-based access
    response.set_cookie(
        key="auth_token",
        value=token,
        max_age=JWT_EXPIRY_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=False,  # Set True if HTTPS in production via env
    )
    return response


@app.post(f"{settings.api_prefix}/auth/logout")
async def auth_logout():
    """Clear the auth cookie."""
    from fastapi.responses import JSONResponse
    response = JSONResponse(content={"status": "logged_out"})
    response.delete_cookie("auth_token")
    return response


@app.get(f"{settings.api_prefix}/auth/me")
async def auth_me(request: Request):
    """Return current user info from token."""
    return {
        "id": getattr(request.state, "user_id", 0),
        "email": getattr(request.state, "user_email", ""),
        "role": getattr(request.state, "user_role", "user"),
    }


# ─── Protected diagnostic endpoint ──────────────────────────────────────

@app.get(f"{settings.api_prefix}/llm-status")
async def llm_status(request: Request):
    """Diagnostic — admin-only, returns minimal info to non-admins."""
    is_admin = getattr(request.state, "user_role", "user") == "admin"
    import os
    from app.rag.llm import _resolve_api_key, _resolve_base_url, _resolve_model

    key = _resolve_api_key()

    # Non-admin users only see whether the key is configured
    if not is_admin:
        return {
            "key_configured": bool(key),
            "model": _resolve_model(),
        }

    # Admin gets full diagnostics
    masked = (key[:6] + "..." + key[-4:]) if len(key) >= 12 else ("EMPTY" if not key else "TOO_SHORT")

    pydantic_key = settings.deepseek_api_key
    env_key = os.environ.get("DEEPSEEK_API_KEY", "")

    return {
        "key_configured": bool(key),
        "key_preview": masked,
        "key_length": len(key),
        "key_source": (
            "pydantic_settings" if pydantic_key
            else "os.environ" if env_key
            else "none"
        ),
        "base_url": _resolve_base_url(),
        "model": _resolve_model(),
        "diagnostics": {
            "pydantic_settings_sees_key": bool(pydantic_key),
            "pydantic_key_length": len(pydantic_key) if pydantic_key else 0,
            "os_environ_sees_key": bool(env_key),
            "os_environ_key_length": len(env_key) if env_key else 0,
            "all_deepseek_env_vars": {
                k: ("<set>" if v else "<empty>")
                for k, v in os.environ.items()
                if k.startswith("DEEPSEEK")
            },
        },
    }


@app.get(f"{settings.api_prefix}/manufacturing-methods")
async def manufacturing_methods():
    """Return reference info on manufacturing methods."""
    return {
        "methods": [
            {
                "code": "SC",
                "name": "Single Crystal",
                "description": (
                    "Investment casting with crystal selector — produces a "
                    "single grain throughout the entire part. Maximum creep "
                    "performance (no grain boundaries to slide along). "
                    "Used for high-pressure turbine blades."
                ),
            },
            {
                "code": "DS",
                "name": "Directionally Solidified",
                "description": (
                    "Columnar grains aligned parallel to the loading axis. "
                    "Better creep than equiaxed, simpler than SC. "
                    "Common for low-pressure turbine blades and vanes."
                ),
            },
            {
                "code": "EQ",
                "name": "Equiaxed",
                "description": (
                    "Conventional investment casting with random grain orientation. "
                    "Lower-cost, used where extreme creep performance is not required. "
                    "Often combined with HIP (hot isostatic pressing) for porosity closure."
                ),
            },
            {
                "code": "Wrought",
                "name": "Wrought (deformed)",
                "description": (
                    "Hot worked by forging, rolling, or extrusion. Solution treated "
                    "and aged to develop precipitation strengthening. "
                    "Used for disks, rings, and components with low γ' content."
                ),
            },
        ]
    }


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
    source: Optional[str] = Query(None, description="curated / custom / imported / any"),
    is_heat_resistant_only: bool = Query(False),
    limit: int = Query(200, le=5000),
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
    if source == "curated":
        stmt = stmt.where(Alloy.is_custom == False, Alloy.is_imported == False)  # noqa: E712
    elif source == "custom":
        stmt = stmt.where(Alloy.is_custom == True)  # noqa: E712
    elif source == "imported":
        stmt = stmt.where(Alloy.is_imported == True)  # noqa: E712
    if is_heat_resistant_only:
        stmt = stmt.where(Alloy.is_heat_resistant == True)  # noqa: E712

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


@app.post(f"{settings.api_prefix}/alloys/custom", response_model=AlloyOut)
async def create_custom_alloy(
    payload: AlloyCustomCreate,
    session: AsyncSession = Depends(get_session_dep),
):
    """Save a user-defined alloy from the Composition Checker."""
    # Check duplicate
    existing = await session.execute(
        select(Alloy).where(Alloy.designation == payload.designation)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            409,
            f"An alloy with designation '{payload.designation}' already exists. "
            "Use a different name."
        )

    # Compute PHACOMP
    elements = await load_elements_from_db(session)
    if not elements:
        from app.phacomp import default_elements
        elements = default_elements()

    composition = Composition.from_wt_dict(payload.composition_wt, base=payload.base)
    phr = calculate_phacomp(composition, elements)

    # Estimate properties
    props = estimate_all_properties(
        composition_wt=payload.composition_wt,
        phacomp_md=phr.Md_gamma,
        phacomp_fgp=phr.gamma_prime_volume_fraction,
        tcp_risk=phr.tcp_risk.value,
    )

    alloy = Alloy(
        designation=payload.designation,
        alloy_class=payload.alloy_class,
        manufacturing_method=props.recommended_manufacturing,  # auto-fill from estimator
        generation=payload.generation,
        composition_wt=payload.composition_wt,
        service_temp_max_c=props.max_service_temperature_c,
        density_g_cm3=phr.estimated_density_g_cm3,
        notes=payload.notes,
        md_gamma=phr.Md_gamma,
        bo_gamma=phr.Bo_gamma,
        nv_gamma=phr.Nv_gamma,
        gamma_prime_volume_fraction=phr.gamma_prime_volume_fraction,
        is_custom=True,
        is_imported=False,
        is_heat_resistant=True,
        created_by_user=payload.created_by_user or "user",
    )
    session.add(alloy)
    await session.commit()
    await session.refresh(alloy)
    return alloy


@app.delete(f"{settings.api_prefix}/alloys/{{alloy_id}}")
async def delete_alloy(
    alloy_id: int,
    session: AsyncSession = Depends(get_session_dep),
):
    """Delete a custom or imported alloy. Curated reference alloys cannot be deleted."""
    result = await session.execute(select(Alloy).where(Alloy.id == alloy_id))
    a = result.scalar_one_or_none()
    if not a:
        raise HTTPException(404, "Alloy not found")
    if not (a.is_custom or a.is_imported):
        raise HTTPException(403, "Curated reference alloys cannot be deleted")
    await session.delete(a)
    await session.commit()
    return {"status": "deleted", "id": alloy_id}


# ─── PHACOMP ─────────────────────────────────────────────────────────────

@app.post(f"{settings.api_prefix}/phacomp/check", response_model=PhacompResponse)
async def phacomp_check(
    payload: CompositionInput, session: AsyncSession = Depends(get_session_dep)
):
    """Run PHACOMP / Md / Bo / Nv check + property estimates on a candidate composition."""
    elements = await load_elements_from_db(session)
    if not elements:
        from app.phacomp import default_elements
        elements = default_elements()

    composition = Composition.from_wt_dict(payload.composition_wt, base=payload.base)
    result = calculate_phacomp(composition, elements)

    # Compute property estimates
    props = estimate_all_properties(
        composition_wt=payload.composition_wt,
        phacomp_md=result.Md_gamma,
        phacomp_fgp=result.gamma_prime_volume_fraction,
        tcp_risk=result.tcp_risk.value,
    )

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
        properties=PropertyEstimatesOut(**props.__dict__),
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
    from app.services.recommender import recommend_alloys

    return await recommend_alloys(session, requirements)


# ─── RAG ─────────────────────────────────────────────────────────────────

@app.post(f"{settings.api_prefix}/rag/query", response_model=RagResponse)
async def rag_query(
    payload: RagQuery, session: AsyncSession = Depends(get_session_dep)
):
    """Query the RAG knowledge base.

    This endpoint is wrapped in extensive try/except so it returns
    a friendly answer instead of HTTP 500 when something goes wrong.
    """
    from app.rag.service import answer_query

    start = perf_counter()
    try:
        answer, sources = await answer_query(
            session,
            payload.query,
            top_k=payload.top_k,
            filter_book_ids=payload.filter_book_ids,
        )
    except Exception as e:
        logger.exception("RAG query failed")
        elapsed_ms = int((perf_counter() - start) * 1000)
        return RagResponse(
            answer=(
                "The knowledge base search encountered an error. "
                "This usually means the search index is not yet ready, "
                "or the LLM service is temporarily unavailable.\n\n"
                f"Technical details: {type(e).__name__}: {str(e)[:200]}"
            ),
            sources=[],
            query=payload.query,
            elapsed_ms=elapsed_ms,
        )
    elapsed_ms = int((perf_counter() - start) * 1000)
    return RagResponse(answer=answer, sources=sources, query=payload.query, elapsed_ms=elapsed_ms)


# ─── CALPHAD ─────────────────────────────────────────────────────────────

@app.post(f"{settings.api_prefix}/calphad/equilibrium")
async def calphad_equilibrium(payload: CalphadEquilibriumRequest):
    """Single equilibrium calculation at a given temperature.

    Returns phase fractions, ~2-5 seconds per call on VPS.
    """
    from app.calphad.service import calculate_equilibrium

    try:
        result = await calculate_equilibrium(
            composition_wt=payload.composition_wt,
            temperature_c=payload.temperature_c,
            base=payload.base,
        )
        return result.to_dict()
    except Exception as e:
        logger.exception("CALPHAD equilibrium failed")
        raise HTTPException(
            status_code=500,
            detail=f"CALPHAD calculation failed: {type(e).__name__}: {str(e)[:200]}",
        )


@app.post(f"{settings.api_prefix}/calphad/phase-diagram")
async def calphad_phase_diagram(payload: CalphadPhaseDiagramRequest):
    """Phase fractions vs temperature.

    Calculates equilibrium at n_points temperatures from t_min to t_max.
    Returns data suitable for stacked-area chart. Time: ~30-60 seconds on VPS.
    """
    from app.calphad.service import calculate_phase_diagram

    try:
        result = await calculate_phase_diagram(
            composition_wt=payload.composition_wt,
            t_min_c=payload.t_min_c,
            t_max_c=payload.t_max_c,
            n_points=payload.n_points,
            base=payload.base,
        )
        return result.to_dict()
    except Exception as e:
        logger.exception("CALPHAD phase diagram failed")
        raise HTTPException(
            status_code=500,
            detail=f"CALPHAD calculation failed: {type(e).__name__}: {str(e)[:200]}",
        )


@app.get(f"{settings.api_prefix}/calphad/info")
async def calphad_info():
    """Information about the loaded TDB database."""
    from app.calphad.service import (
        DEFAULT_TDB_PATH, SUPPORTED_ELEMENTS, DEFAULT_PHASES, _load_database
    )
    info = {
        "tdb_path": str(DEFAULT_TDB_PATH),
        "tdb_exists": DEFAULT_TDB_PATH.exists(),
        "supported_elements": list(SUPPORTED_ELEMENTS),
        "default_phases": list(DEFAULT_PHASES),
    }
    if DEFAULT_TDB_PATH.exists():
        try:
            db = _load_database(DEFAULT_TDB_PATH)
            info["loaded"] = True
            info["all_phases_in_db"] = sorted(db.phases.keys())
            info["all_elements_in_db"] = sorted(
                e for e in db.elements if e not in ("VA", "/-")
            )
        except Exception as e:
            info["loaded"] = False
            info["error"] = str(e)
    return info


@app.post(f"{settings.api_prefix}/calphad/microstructure-svg")
async def calphad_microstructure_svg(payload: CalphadEquilibriumRequest):
    """Generate SVG visualization of microstructure based on CALPHAD result."""
    from app.calphad.service import calculate_equilibrium
    from app.calphad.microstructure import generate_microstructure_svg

    try:
        eq = await calculate_equilibrium(
            composition_wt=payload.composition_wt,
            temperature_c=payload.temperature_c,
            base=payload.base,
        )
        phases_json = [
            {"name": p.name, "fraction_mol": p.fraction_mol}
            for p in eq.phases
        ]
        svg = generate_microstructure_svg(phases_json)
        return {
            "svg": svg,
            "phases": phases_json,
            "temperature_c": payload.temperature_c,
            "elapsed_ms": eq.elapsed_ms,
        }
    except Exception as e:
        logger.exception("Microstructure SVG failed")
        raise HTTPException(status_code=500, detail=str(e)[:300])


@app.post(f"{settings.api_prefix}/calphad/pseudo-binary")
async def calphad_pseudo_binary(payload: CalphadPseudoBinaryRequest):
    """Phase fractions as one element varies, at fixed temperature."""
    from app.calphad.service import calculate_pseudo_binary

    try:
        result = await calculate_pseudo_binary(
            base_composition_wt=payload.composition_wt,
            varied_element=payload.varied_element,
            pct_min=payload.pct_min,
            pct_max=payload.pct_max,
            temperature_c=payload.temperature_c,
            n_points=payload.n_points,
            base=payload.base,
        )
        return result.to_dict()
    except Exception as e:
        logger.exception("Pseudo-binary CALPHAD failed")
        raise HTTPException(
            status_code=500,
            detail=f"Pseudo-binary calculation failed: {type(e).__name__}: {str(e)[:200]}",
        )


@app.post(f"{settings.api_prefix}/calphad/characteristic-temperatures")
async def calphad_characteristic_temperatures(payload: CalphadCharacteristicTempsRequest):
    """Auto-detect solidus, liquidus, γ' solvus from a phase diagram scan."""
    from app.calphad.service import find_characteristic_temperatures

    try:
        result = await find_characteristic_temperatures(
            composition_wt=payload.composition_wt,
            base=payload.base,
            t_min_c=payload.t_min_c,
            t_max_c=payload.t_max_c,
            n_points=payload.n_points,
        )
        return {
            "solidus_c": result.solidus_c,
            "liquidus_c": result.liquidus_c,
            "gamma_prime_solvus_c": result.gamma_prime_solvus_c,
            "elapsed_ms": result.elapsed_ms,
        }
    except Exception as e:
        logger.exception("Characteristic temperatures failed")
        raise HTTPException(
            status_code=500,
            detail=str(e)[:300],
        )


@app.post(f"{settings.api_prefix}/technology/advice")
async def technology_advice(
    payload: TechnologyAdviceRequest,
    session: AsyncSession = Depends(get_session_dep),
):
    """Combined: assess castability AND generate AI melt practice advice."""
    from app.services.technology_advisor import assess_technology
    from app.services.melt_practice import generate_melt_practice

    composition_wt = payload.composition_wt
    fgp = (payload.properties or {}).get("gamma_prime_volume_fraction") if payload.properties else None

    try:
        # Tech assessment (deterministic + optionally CALPHAD)
        assessment = await assess_technology(
            composition_wt=composition_wt,
            gamma_prime_volume_fraction=fgp,
            use_calphad=payload.use_calphad,
            base="Ni",
        )

        # AI advice based on the recommended method
        advice = await generate_melt_practice(
            composition_wt=composition_wt,
            method=assessment.recommended_method,
            designation=payload.designation,
            base="Ni",
        )

        return {
            "assessment": {
                "solidus_c": assessment.solidus_c,
                "liquidus_c": assessment.liquidus_c,
                "freezing_range_c": assessment.freezing_range_c,
                "fluidity_score": assessment.fluidity_score,
                "fluidity_explanation": assessment.fluidity_explanation,
                "recommended_method": assessment.recommended_method,
                "method_rationale": assessment.method_rationale,
                "atmosphere": assessment.atmosphere,
                "atmosphere_reason": assessment.atmosphere_reason,
                "solidification_source": assessment.solidification_source,
            },
            "advice": {
                "charge_materials": advice.charge_materials,
                "melting_sequence": advice.melting_sequence,
                "process_parameters": advice.process_parameters,
                "common_defects": advice.common_defects,
                "sources_used": advice.sources_used,
                "llm_model": advice.llm_model,
                "is_fallback": advice.is_fallback,
            },
        }
    except Exception as e:
        logger.exception("Technology advice failed")
        raise HTTPException(
            status_code=500,
            detail=str(e)[:300],
        )


# ─── Admin / maintenance ─────────────────────────────────────────────────

@app.post(f"{settings.api_prefix}/admin/backfill-estimates")
async def admin_backfill_estimates(
    session: AsyncSession = Depends(get_session_dep),
):
    """Backfill PHACOMP, T_max, σ_100h for all alloys missing them.

    Equivalent to running `python -m scripts.backfill_estimates` from CLI,
    but accessible from the UI when the user discovers that PHACOMP values
    are missing. Takes 30-60 seconds for ~280 alloys; returns counts.
    """
    from sqlalchemy import select as sa_select
    from app.phacomp import default_elements, calculate_phacomp, Composition
    from app.properties.estimator import (
        estimate_max_service_temperature,
        estimate_creep_strength_100h,
    )

    elements = default_elements()
    result = await session.execute(sa_select(Alloy).order_by(Alloy.id))
    alloys = list(result.scalars().all())

    updated_phacomp = 0
    updated_t = 0
    updated_strength = 0
    failed = 0

    for alloy in alloys:
        comp = alloy.composition_wt or {}
        if not comp:
            continue

        # Determine base
        ni = comp.get("Ni", 0)
        co = comp.get("Co", 0)
        fe = comp.get("Fe", 0)
        if co > max(ni, fe):
            base = "Co"
        elif fe > ni:
            base = "Fe"
        else:
            base = "Ni"

        try:
            composition_obj = Composition.from_wt_dict(comp, base=base)
            if alloy.md_gamma is None or alloy.gamma_prime_volume_fraction is None:
                phr = calculate_phacomp(composition_obj, elements)
                if alloy.md_gamma is None:
                    alloy.md_gamma = phr.Md_gamma
                    alloy.bo_gamma = phr.Bo_gamma
                    alloy.nv_gamma = phr.Nv_gamma
                    updated_phacomp += 1
                if alloy.gamma_prime_volume_fraction is None:
                    alloy.gamma_prime_volume_fraction = phr.gamma_prime_volume_fraction
                if alloy.density_g_cm3 is None:
                    alloy.density_g_cm3 = phr.estimated_density_g_cm3
        except Exception:
            failed += 1
            continue

        md = alloy.md_gamma or 0.92
        fgp = alloy.gamma_prime_volume_fraction or 0.30

        if alloy.service_temp_max_c is None:
            try:
                t_max, _ = estimate_max_service_temperature(comp, md, fgp)
                alloy.service_temp_max_c = round(t_max, 0)
                updated_t += 1
            except Exception:
                pass

        if alloy.creep_strength_100h_mpa is None:
            test_t = alloy.service_temp_max_c or 950
            try:
                sigma, _ = estimate_creep_strength_100h(comp, fgp, test_t)
                alloy.creep_strength_100h_mpa = round(sigma, 0)
                updated_strength += 1
            except Exception:
                pass

    await session.commit()

    return {
        "total_alloys": len(alloys),
        "updated_phacomp": updated_phacomp,
        "updated_t_max": updated_t,
        "updated_strength": updated_strength,
        "failed": failed,
    }


# ─── Stats ───────────────────────────────────────────────────────────────

@app.get(f"{settings.api_prefix}/stats")
async def get_stats(session: AsyncSession = Depends(get_session_dep)):
    from sqlalchemy import func as sa_func

    n_alloys = (await session.execute(select(sa_func.count(Alloy.id)))).scalar_one()
    n_alloys_custom = (
        await session.execute(
            select(sa_func.count(Alloy.id)).where(Alloy.is_custom == True)  # noqa: E712
        )
    ).scalar_one()
    n_alloys_imported = (
        await session.execute(
            select(sa_func.count(Alloy.id)).where(Alloy.is_imported == True)  # noqa: E712
        )
    ).scalar_one()

    n_elements = (await session.execute(select(sa_func.count(Element.id)))).scalar_one()
    from app.db.models import Book, DocumentChunk
    n_books = (await session.execute(select(sa_func.count(Book.id)))).scalar_one()
    n_chunks = (await session.execute(select(sa_func.count(DocumentChunk.id)))).scalar_one()

    return {
        "alloys": n_alloys,
        "alloys_custom": n_alloys_custom,
        "alloys_imported": n_alloys_imported,
        "alloys_curated": n_alloys - n_alloys_custom - n_alloys_imported,
        "elements": n_elements,
        "books": n_books,
        "rag_chunks": n_chunks,
    }
