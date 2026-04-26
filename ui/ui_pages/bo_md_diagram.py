"""Interactive Bo-Md diagram of all reference alloys."""

from __future__ import annotations

import httpx
from nicegui import ui


def render(backend_url: str):
    ui.label("Bo-Md Diagram").classes("text-2xl font-bold m-4")
    ui.label(
        "Each marker is a reference alloy in the database. "
        "Hover for composition. Larger markers indicate higher γ' volume fraction. "
        "Color by alloy class."
    ).classes("text-sm text-slate-600 mx-4 mb-3")

    plot_container = ui.element("div").classes("w-full px-4")
    legend_box = ui.element("div").classes("mx-4 my-2")

    async def load_and_plot():
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.get(f"{backend_url}/api/alloys", params={"limit": 500})
                r.raise_for_status()
                alloys = r.json()
        except Exception as e:
            with plot_container:
                ui.label(f"Error loading alloys: {e}").classes("text-red-500")
            return

        # Filter alloys with valid PHACOMP values
        with_phacomp = [a for a in alloys if a.get("md_gamma") and a.get("bo_gamma")]
        if not with_phacomp:
            with plot_container:
                ui.label(
                    "No alloys with PHACOMP values yet. Run database seeding first."
                ).classes("text-amber-700")
            return

        # Build traces grouped by alloy_class
        classes: dict[str, list] = {}
        for a in with_phacomp:
            classes.setdefault(a["alloy_class"], []).append(a)

        color_map = {
            "Ni-base":    "#3b82f6",  # blue
            "Co-base":    "#ef4444",  # red
            "Fe-Ni-base": "#10b981",  # green
            "Other":      "#6b7280",
        }

        traces = []
        for cls, items in classes.items():
            traces.append({
                "type": "scatter",
                "mode": "markers+text",
                "name": cls,
                "x": [a["md_gamma"] for a in items],
                "y": [a["bo_gamma"] for a in items],
                "text": [a["designation"] for a in items],
                "textposition": "top center",
                "textfont": {"size": 9},
                "marker": {
                    "size": [
                        max(8, (a.get("gamma_prime_volume_fraction") or 0.3) * 30)
                        for a in items
                    ],
                    "color": color_map.get(cls, "#6b7280"),
                    "opacity": 0.75,
                    "line": {"width": 1, "color": "white"},
                },
                "hovertemplate": (
                    "<b>%{text}</b><br>"
                    "Md_γ: %{x:.4f}<br>"
                    "Bo_γ: %{y:.4f}<br>"
                    "<extra></extra>"
                ),
                "customdata": [
                    [a.get("manufacturing_method"), a.get("generation"),
                     a.get("service_temp_max_c"), a.get("gamma_prime_volume_fraction")]
                    for a in items
                ],
            })

        # Reference: pure Ni (Md=0.717, Bo=0.514)
        traces.append({
            "type": "scatter",
            "mode": "markers+text",
            "name": "Pure Ni",
            "x": [0.717],
            "y": [0.514],
            "text": ["Ni"],
            "textposition": "bottom center",
            "marker": {"size": 12, "color": "#000", "symbol": "star"},
            "showlegend": True,
            "hovertemplate": "<b>Pure Ni</b><br>Md=0.717<br>Bo=0.514<extra></extra>",
        })

        # Morinaga's "design target region" outline (approximate)
        # Box around (Md=0.86-0.93, Bo=0.66-0.78)
        traces.append({
            "type": "scatter",
            "mode": "lines",
            "name": "Design target zone",
            "x": [0.860, 0.930, 0.930, 0.860, 0.860],
            "y": [0.660, 0.660, 0.780, 0.780, 0.660],
            "line": {"color": "rgba(245,158,11,0.7)", "dash": "dash", "width": 2},
            "fill": "toself",
            "fillcolor": "rgba(245,158,11,0.08)",
            "hoverinfo": "skip",
            "showlegend": True,
        })

        # Layout
        layout = {
            "title": "Bo-Md Diagram (d-electrons concept, Morinaga)",
            "xaxis": {
                "title": "Md_γ (eV)",
                "gridcolor": "#e5e7eb",
                "zeroline": False,
            },
            "yaxis": {
                "title": "Bo_γ (bond order)",
                "gridcolor": "#e5e7eb",
                "zeroline": False,
            },
            "hovermode": "closest",
            "plot_bgcolor": "#fafafa",
            "height": 700,
            "legend": {"orientation": "v", "x": 1.02, "y": 1},
            "margin": {"l": 60, "r": 200, "t": 60, "b": 60},
        }

        config = {"responsive": True, "displaylogo": False}

        plot_container.clear()
        with plot_container:
            ui.plotly({"data": traces, "layout": layout, "config": config}).classes("w-full")

        # Legend / explanation
        legend_box.clear()
        with legend_box:
            with ui.expansion("How to read this diagram", icon="help_outline").classes("w-full"):
                ui.markdown("""
- **Md_γ** (x-axis): average d-orbital energy of the γ matrix. Lower = more stable solid solution.
- **Bo_γ** (y-axis): average bond order of the γ matrix. Higher = stronger covalent bonding.
- **Marker size**: γ' volume fraction (estimated). Larger = more γ'-strengthened.
- **Yellow zone**: empirical "design target region" from Morinaga & Murata where high-performance Ni-base superalloys cluster.
- **Black star**: pure Ni reference.

**Design strategy** (per Morinaga, Caron, Reed): aim for a position **inside the design target zone**, which empirically correlates with optimal balance of strength, TCP-stability, and oxidation resistance.

⚠ Md/Bo values shown are computed by AlloyForge's internal partitioning model and may differ
from published Morinaga values by ±0.05 eV. The relative ordering of alloys is reliable.
                """).classes("text-sm")

    ui.timer(0.1, load_and_plot, once=True)
