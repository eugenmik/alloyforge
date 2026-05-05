"""AI-powered melting practice and charge preparation guidance.

Uses DeepSeek LLM with RAG context (retrieved from indexed metallurgical
literature) to generate practical advice about:
  - Charge material selection (what raw materials, purity grades)
  - Melting sequence (which elements to add when)
  - Temperatures, holds, atmosphere control
  - Common defects and how to avoid them

The output is intended to give a foundry engineer a starting point —
NOT a substitute for in-house process development.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional


logger = logging.getLogger("alloyforge.melt_practice")


# ─── Result types ───────────────────────────────────────────────────────


@dataclass
class MeltPracticeAdvice:
    """AI-generated melting and charge preparation advice."""
    charge_materials: str   # Markdown text
    melting_sequence: str   # Markdown text
    process_parameters: str  # Temperatures, vacuum levels, holds (markdown)
    common_defects: str     # Markdown text
    sources_used: list[str]  # Cited references
    llm_model: str           # Which LLM produced this
    is_fallback: bool        # True if RAG/LLM unavailable; static template used


SYSTEM_PROMPT = """You are an expert metallurgist with 30 years of industrial \
experience in vacuum induction melting and investment casting of nickel-base \
superalloys.

Your task: given a target alloy composition and recommended casting method, \
write a CONCISE practical guide for a foundry engineer. Do NOT lecture. \
Do NOT explain basic concepts. Assume the reader knows what VIM, VAR, \
investment casting, and grain refinement mean.

Output format: 4 sections in markdown, each strictly under 200 words:

### 1. Charge Materials
List specific raw materials with required purity grades (e.g., "Ni cathode 99.95%", \
"electrolytic Cr 99.5% with O ≤ 200 ppm"). Mention master alloys to use for \
problematic additions (e.g., Ni-Al master for Al, Ni-Hf for Hf to avoid losses).

### 2. Melting Sequence
List the order of additions during VIM. Be specific: "Step 1: Charge Ni cathode + \
heavy refractories (W, Mo, Ta) into crucible. Step 2: ..." etc. Mention typical \
charge weights and what not to mix.

### 3. Process Parameters
Specify: vacuum levels (e.g., "5×10⁻³ mbar before melt-down"), superheat above \
liquidus (e.g., "70-90°C"), pour temperature, hold times, and whether VAR \
remelt is needed.

### 4. Common Defects to Avoid
List 3-5 specific defects (freckles, white spots, dross, hot tears, etc.) and the \
SPECIFIC process-side mitigation. Cite literature when context provides it.

Use [source: title, page] inline when context provides specific guidance. \
Be direct, concrete, and practical."""


def _format_composition_for_prompt(composition_wt: dict[str, float], base: str) -> str:
    """Format composition for the LLM prompt."""
    sorted_els = sorted(composition_wt.items(), key=lambda kv: -kv[1])
    parts = []
    for el, wt in sorted_els:
        if wt < 0.001:
            continue
        if wt < 0.5:
            parts.append(f"{el}={wt:.3f}")
        else:
            parts.append(f"{el}={wt:.2f}")
    return f"Composition (wt%): {', '.join(parts)}; balance {base}."


def _fallback_advice(composition_wt: dict[str, float], method: str, base: str) -> MeltPracticeAdvice:
    """Static template used when LLM is unavailable."""
    is_vacuum = method in ("SC", "DS", "EQ_VAC", "Wrought")
    has_re = composition_wt.get("Re", 0) > 0.5
    has_hf = composition_wt.get("Hf", 0) > 0.05
    has_al = composition_wt.get("Al", 0) > 1
    has_ti = composition_wt.get("Ti", 0) > 0.5

    charge = "**Required raw materials (typical purity grades):**\n\n"
    charge += "- **Ni cathode** 99.95% min, S ≤ 30 ppm, O ≤ 100 ppm\n"
    if composition_wt.get("Co", 0) > 0:
        charge += "- **Electrolytic Co** 99.9%, S ≤ 50 ppm\n"
    if composition_wt.get("Cr", 0) > 0:
        charge += "- **Aluminothermic Cr** 99.5%, N ≤ 100 ppm, low O\n"
    if composition_wt.get("Mo", 0) > 0:
        charge += "- **Mo briquettes** 99.95%, sintered grade\n"
    if composition_wt.get("W", 0) > 0:
        charge += "- **W rod or pellet** 99.95%\n"
    if has_re:
        charge += "- **Re pellet** 99.99% (expensive — control losses)\n"
    if composition_wt.get("Ta", 0) > 0:
        charge += "- **Ta wire or sheet** 99.95%, low O grade\n"
    if has_al:
        charge += "- **Ni-Al master alloy** (50% Al typical) — preferred over pure Al\n"
    if has_ti:
        charge += "- **Ni-Ti master alloy** or Ti sponge (low-O grade)\n"
    if has_hf:
        charge += "- **Ni-Hf master alloy** (10-30% Hf) — pure Hf burns\n"

    sequence = (
        "**Typical VIM melting sequence:**\n\n"
        "1. **Charge heavy refractories first** (W, Mo, Ta) plus Ni cathode at the bottom\n"
        "2. **Pump down to ≤ 5×10⁻³ mbar** before applying power\n"
        "3. **Melt-down at ~30 kW/100 kg charge** until clear pool forms\n"
        "4. **Add Cr and Co** once main charge is liquid\n"
    )
    if has_re:
        sequence += "5. **Add Re last among refractories** — minimize evaporation losses\n"
    if has_al or has_ti:
        sequence += (
            f"{6 if has_re else 5}. **Add Ni-Al / Ni-Ti masters** at lower temperature "
            "(near liquidus + 30°C) to minimize Al/Ti vapor losses\n"
        )
    if has_hf:
        sequence += "7. **Add Ni-Hf master last** before pour, hold for ≤ 2 minutes (Hf reactive with crucible)\n"
    sequence += "8. **Final stir** with melt at superheat, then **pour or VAR ingot**\n"

    proc = (
        "**Process parameters:**\n\n"
        f"- **Atmosphere:** {'Vacuum (≤ 5×10⁻³ mbar)' if is_vacuum else 'Argon shielding'}\n"
        "- **Superheat:** typically 70-100°C above liquidus\n"
        "- **Crucible:** dense alumina or magnesia for vacuum melts; "
        "avoid Si-bonded refractories\n"
    )
    if method == "SC":
        proc += (
            "- **Casting:** investment shell preheated to ~1500°C, "
            "withdrawal rate 3-6 mm/min in directional furnace with seed selection\n"
            "- **VAR remelt** strongly recommended for highest cleanliness\n"
        )
    elif method == "DS":
        proc += (
            "- **Casting:** investment shell preheated to ~1450°C, "
            "withdrawal rate 5-10 mm/min in HRS or LMC furnace\n"
        )
    elif method in ("EQ_VAC", "EQ_AIR"):
        proc += "- **Mold preheat:** 900-1100°C; pour temperature liquidus + 80-120°C\n"

    defects = (
        "**Common defects and mitigation:**\n\n"
        "- **Freckles** (channel segregation in DS/SC): "
        "increase thermal gradient, reduce withdrawal rate, control heavy elements (W, Re)\n"
        "- **Hot tears** (in EQ casting): improve mold compliance, "
        "control pouring temperature, optimize gating\n"
        "- **White spots** (in VAR ingots for wrought): control electrode quality, "
        "avoid high power inputs at top of ingot\n"
    )
    if has_al or has_ti:
        defects += (
            "- **Dross / Al₂O₃ inclusions:** strict vacuum, clean charge surface, "
            "avoid Al/Ti loss into refractory\n"
        )
    if has_hf:
        defects += "- **HfO₂ inclusions:** add Ni-Hf master late, minimize hold time\n"

    return MeltPracticeAdvice(
        charge_materials=charge,
        melting_sequence=sequence,
        process_parameters=proc,
        common_defects=defects,
        sources_used=["Static template (LLM unavailable)"],
        llm_model="fallback",
        is_fallback=True,
    )


async def generate_melt_practice(
    composition_wt: dict[str, float],
    method: str,
    designation: Optional[str] = None,
    base: str = "Ni",
) -> MeltPracticeAdvice:
    """Generate AI advice using DeepSeek with RAG context.

    Falls back to static template if LLM or RAG unavailable.
    """
    from app.rag.llm import get_client
    from app.db.session import AsyncSessionLocal

    comp_str = _format_composition_for_prompt(composition_wt, base)
    designation_str = f"alloy '{designation}'" if designation else "this alloy"

    rag_context = ""
    sources_used: list[str] = []

    try:
        from app.rag.service import retrieve_chunks
        # Build a focused RAG query
        query = (
            f"melting practice charge preparation VIM investment casting "
            f"{method} {designation or ''} "
            f"superalloy nickel base"
        )

        async with AsyncSessionLocal() as session:
            chunks = await retrieve_chunks(session, query, top_k=4)

        if chunks:
            rag_lines = []
            for i, (chunk, book, _score) in enumerate(chunks):
                title = book.title_en or book.title_ru or "unknown"
                page = chunk.page_num if chunk.page_num else "?"
                rag_lines.append(
                    f"[Source {i+1}: {title}, p.{page}]\n{chunk.chunk_text[:600]}"
                )
                sources_used.append(f"{title}, p.{page}")
            rag_context = "\n\n".join(rag_lines)
    except Exception as e:
        logger.warning(f"RAG retrieval for melt practice failed: {e}")
        rag_context = ""

    user_prompt = f"""I need melting and casting guidance for {designation_str}.

{comp_str}

Recommended casting method: **{method}**
({"single-crystal" if method == "SC"
   else "directionally solidified" if method == "DS"
   else "equiaxed in vacuum" if method == "EQ_VAC"
   else "equiaxed in argon/air" if method == "EQ_AIR"
   else "wrought processing"})

{"Reference excerpts from technical literature:" if rag_context else ""}
{rag_context}

Write a CONCISE practical guide using the format specified in your system prompt.
"""

    try:
        client = get_client()
        response = await client.chat(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,
            max_tokens=2000,
            timeout=60,
        )

        if response.startswith("(LLM"):
            # LLM unavailable
            logger.warning("LLM returned error placeholder")
            return _fallback_advice(composition_wt, method, base)

        # Parse the markdown response into sections
        sections = {"charge_materials": "", "melting_sequence": "",
                    "process_parameters": "", "common_defects": ""}
        current = None
        for line in response.split("\n"):
            stripped = line.strip()
            if stripped.startswith("### 1") or "Charge Material" in stripped:
                current = "charge_materials"
                continue
            elif stripped.startswith("### 2") or "Melting Sequence" in stripped:
                current = "melting_sequence"
                continue
            elif stripped.startswith("### 3") or "Process Parameter" in stripped:
                current = "process_parameters"
                continue
            elif stripped.startswith("### 4") or "Common Defect" in stripped:
                current = "common_defects"
                continue
            if current is not None:
                sections[current] += line + "\n"

        # If parsing failed (no headers found), put everything in first section
        if not any(sections.values()):
            sections["charge_materials"] = response
            sections["melting_sequence"] = "(see above)"
            sections["process_parameters"] = "(see above)"
            sections["common_defects"] = "(see above)"

        return MeltPracticeAdvice(
            charge_materials=sections["charge_materials"].strip(),
            melting_sequence=sections["melting_sequence"].strip(),
            process_parameters=sections["process_parameters"].strip(),
            common_defects=sections["common_defects"].strip(),
            sources_used=sources_used or ["LLM general knowledge (no RAG match)"],
            llm_model="deepseek-chat",
            is_fallback=False,
        )
    except Exception as e:
        logger.exception(f"LLM call for melt practice failed")
        return _fallback_advice(composition_wt, method, base)
