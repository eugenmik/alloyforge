"""Generate SVG microstructure visualization from CALPHAD phase fractions.

Realistic-looking image of γ + γ' + carbides + TCP phases.
γ is shown as the background matrix.
γ' is shown as cuboidal/spherical precipitates (characteristic morphology).
TCP phases (σ, μ) are shown as red needles (their typical morphology).
Carbides as small red dots on grain boundaries.
"""

from __future__ import annotations

import math
import random


PHASE_COLORS = {
    "FCC_A1":   "#3b82f6",  # γ matrix - blue
    "FCC_L12":  "#f59e0b",  # γ' - amber/yellow
    "BCC_A2":   "#10b981",  # green
    "HCP_A3":   "#8b5cf6",  # purple
    "SIGMA":    "#ef4444",  # red
    "MU_PHASE": "#dc2626",  # dark red
    "P_PHASE":  "#991b1b",  # darker red
    "LIQUID":   "#94a3b8",  # gray
    "CARBIDE":  "#1e293b",  # dark slate
}


def generate_microstructure_svg(
    phases: list[dict],
    width: int = 500,
    height: int = 300,
    seed: int = 42,
) -> str:
    """Generate SVG showing microstructure based on phase fractions.

    `phases` is a list of dicts with keys: name, fraction_mol (0-1).
    Returns an SVG string ready to be embedded.
    """
    random.seed(seed)

    # Get fractions
    phase_dict = {p["name"]: p["fraction_mol"] for p in phases}

    f_gamma = phase_dict.get("FCC_A1", 0)
    f_gamma_p = phase_dict.get("FCC_L12", 0)
    f_bcc = phase_dict.get("BCC_A2", 0)
    f_hcp = phase_dict.get("HCP_A3", 0)
    f_sigma = phase_dict.get("SIGMA", 0)
    f_mu = phase_dict.get("MU_PHASE", 0)
    f_p = phase_dict.get("P_PHASE", 0)
    f_liquid = phase_dict.get("LIQUID", 0)

    f_tcp = f_sigma + f_mu + f_p

    # Determine background color based on dominant matrix phase
    if f_liquid > 0.5:
        bg = PHASE_COLORS["LIQUID"]
        bg_label = "Liquid"
    elif f_bcc > f_gamma:
        bg = PHASE_COLORS["BCC_A2"]
        bg_label = "BCC matrix"
    elif f_hcp > f_gamma:
        bg = PHASE_COLORS["HCP_A3"]
        bg_label = "HCP matrix"
    else:
        bg = PHASE_COLORS["FCC_A1"]
        bg_label = "γ matrix"

    parts = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {width} {height}" '
        f'style="border: 1px solid #cbd5e1; border-radius: 4px; background: white;">'
    )

    # Draw matrix background
    parts.append(f'<rect width="{width}" height="{height}" fill="{bg}" opacity="0.85"/>')

    # If liquid is the matrix, add wavy texture
    if f_liquid > 0.5:
        parts.append(
            '<defs><pattern id="liquid-pattern" width="20" height="20" '
            'patternUnits="userSpaceOnUse">'
            '<path d="M0,10 Q5,5 10,10 T20,10" stroke="#cbd5e1" '
            'stroke-width="1" fill="none" opacity="0.3"/></pattern></defs>'
        )
        parts.append(
            f'<rect width="{width}" height="{height}" fill="url(#liquid-pattern)"/>'
        )
    else:
        # Add subtle grain boundaries
        n_boundaries = 4
        for i in range(n_boundaries):
            x1 = random.uniform(0, width)
            y1 = random.uniform(0, height)
            x2 = x1 + random.uniform(-200, 200)
            y2 = y1 + random.uniform(-100, 100)
            parts.append(
                f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" '
                f'stroke="#1e293b" stroke-width="1" opacity="0.15"/>'
            )

    # Draw γ' precipitates as cuboids (the characteristic morphology)
    # The total area should be proportional to f_gamma_p
    if f_gamma_p > 0.01:
        # Estimate number and size of cuboids
        # Total area to cover: f_gamma_p * width * height
        # Each cuboid: ~12x12 px
        target_area = f_gamma_p * width * height
        cuboid_size = 14
        cuboid_area = cuboid_size * cuboid_size
        n_cuboids = int(target_area / cuboid_area * 0.85)  # slight underfill for clarity

        # Place in a near-grid pattern with jitter (mimics γ' aging morphology)
        cols = int(math.sqrt(n_cuboids * width / max(height, 1))) + 1
        rows = int(n_cuboids / max(cols, 1)) + 1
        x_step = width / max(cols, 1)
        y_step = height / max(rows, 1)

        placed = 0
        for r in range(rows + 1):
            for c in range(cols + 1):
                if placed >= n_cuboids:
                    break
                cx = c * x_step + random.uniform(-x_step * 0.25, x_step * 0.25)
                cy = r * y_step + random.uniform(-y_step * 0.25, y_step * 0.25)
                if not (0 <= cx <= width - cuboid_size
                        and 0 <= cy <= height - cuboid_size):
                    continue
                # Slight rotation for variety
                angle = random.uniform(-15, 15)
                parts.append(
                    f'<rect x="{cx:.0f}" y="{cy:.0f}" '
                    f'width="{cuboid_size}" height="{cuboid_size}" '
                    f'fill="{PHASE_COLORS["FCC_L12"]}" stroke="white" '
                    f'stroke-width="0.5" opacity="0.92" '
                    f'transform="rotate({angle:.0f} {cx + cuboid_size/2:.0f} '
                    f'{cy + cuboid_size/2:.0f})"/>'
                )
                placed += 1

    # Draw TCP phases as needles (the famous "topologically close packed" needles)
    if f_tcp > 0.001:
        n_needles = int(f_tcp * 100) + 1
        for _ in range(min(n_needles, 25)):
            cx = random.uniform(20, width - 20)
            cy = random.uniform(20, height - 20)
            angle = random.uniform(0, 360)
            length = random.uniform(15, 35)
            angle_rad = math.radians(angle)
            x2 = cx + length * math.cos(angle_rad)
            y2 = cy + length * math.sin(angle_rad)
            color = PHASE_COLORS["SIGMA"] if f_sigma >= f_mu else PHASE_COLORS["MU_PHASE"]
            parts.append(
                f'<line x1="{cx:.0f}" y1="{cy:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" '
                f'stroke="{color}" stroke-width="2.5" opacity="0.85" '
                'stroke-linecap="round"/>'
            )

    # Legend
    legend_y = height - 60
    parts.append(
        f'<rect x="10" y="{legend_y}" width="180" height="50" '
        f'fill="white" opacity="0.92" stroke="#cbd5e1" rx="3"/>'
    )
    parts.append(
        f'<text x="20" y="{legend_y + 15}" font-size="11" '
        f'font-family="sans-serif" fill="#1e293b">'
        f'{bg_label}: {f_gamma * 100:.1f}%</text>'
    )
    if f_gamma_p > 0.01:
        parts.append(
            f'<rect x="20" y="{legend_y + 22}" width="10" height="10" '
            f'fill="{PHASE_COLORS["FCC_L12"]}"/>'
        )
        parts.append(
            f'<text x="34" y="{legend_y + 31}" font-size="11" '
            f'font-family="sans-serif" fill="#1e293b">'
            f'γ\': {f_gamma_p * 100:.1f}%</text>'
        )
    if f_tcp > 0.001:
        parts.append(
            f'<line x1="20" y1="{legend_y + 42}" x2="32" y2="{legend_y + 42}" '
            f'stroke="{PHASE_COLORS["SIGMA"]}" stroke-width="2"/>'
        )
        parts.append(
            f'<text x="36" y="{legend_y + 45}" font-size="11" '
            f'font-family="sans-serif" fill="#1e293b">'
            f'TCP: {f_tcp * 100:.2f}%</text>'
        )

    parts.append('</svg>')
    return "".join(parts)
