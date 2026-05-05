"""Help & User Guide — comprehensive end-user documentation."""

from __future__ import annotations

from nicegui import ui


def render(public_backend_url: str):
    with ui.column().classes("w-full q-pa-md").style("max-width: 1100px; margin: 0 auto"):

        ui.label("Help & User Guide").classes("text-2xl text-weight-bold q-mb-sm")
        ui.label(
            "AlloyForge is a research tool that helps metallurgical engineers design and "
            "select heat-resistant nickel-, cobalt-, and iron-based superalloys. "
            "This guide explains every page in the application and how to interpret "
            "the results."
        ).classes("text-sm text-slate-600 q-mb-md")

        # ─── Quick start ─────────────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            ui.label("Quick start").classes("text-lg text-weight-bold")
            ui.markdown(
                """
**Typical workflow:**

1. Open the **Design Recommender** to find candidate alloys for your application
2. Use the **Alloy Database** to browse details of any specific alloy
3. Open **Composition Checker** to test "what if" composition tweaks
4. Validate promising candidates with **CALPHAD Analysis** for higher-fidelity
   thermodynamic calculation
5. Visualize all alloys side-by-side on the **Bo-Md Diagram**
6. Ask free-form questions in the **Knowledge Chat**

If you create a promising composition in the Composition Checker, you can
save it to your database with the **Save as new alloy** button.
                """
            ).classes("text-sm")

        # ─── Composition Checker ─────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            with ui.row().classes("items-center"):
                ui.icon("science", size="2em").classes("text-blue-600 q-mr-sm")
                ui.label("Composition Checker").classes("text-lg text-weight-bold")

            ui.markdown(
                """
**Purpose:** test any composition you can imagine and instantly see whether
it will perform as a heat-resistant alloy.

**How to use:**

- Type the weight percentage of each element. The base element (Ni / Co / Fe)
  fills the rest automatically — you don't have to make the numbers add up to 100.
- Results appear within a second of editing.
- Click **CMSX-4 preset** to start from a well-known reference composition.
- Click **Clear** to zero everything and start fresh.
- Click **Save as new alloy** to add your composition to the database under
  a name of your choice. Saved alloys appear in the Alloy Database, on the
  Bo-Md diagram (as blue stars), and in the Design Recommender ranking.

**Engineering Property Estimates panel** shows the four most important
practical results:

- **Max service temperature** — the highest operating temperature this alloy
  can be expected to handle long-term. The ±value tells you how confident
  the estimate is.

- **Creep strength σ_100h** — how much stress the alloy can withstand for
  100 hours before rupturing at high temperature. Higher = stronger.

- **Castability** — a 1-to-5 score for how easy this alloy is to cast.
  5 = excellent (no special precautions needed), 1 = poor (high risk of
  segregation, oxide pickup, or porosity). The text underneath explains
  the main concern.

- **Recommended manufacturing method** — what casting or forming process
  best suits this alloy. The 4 options are explained on the Alloy Database
  page. The text underneath explains why this method was chosen.

- **Long-term stability bar** — how resistant the alloy is to forming
  brittle TCP phases (σ, μ, P, R) over thousands of hours of service.
  Green = excellent/good, yellow = marginal, red = poor.

**Important — these are estimates:** the values come from a regression
model fitted to 40 reference alloys. Typical accuracy is ±80°C on
temperature and ±25% on strength. Use them for **screening** new ideas,
not as final design values. Always validate critical compositions with
experimental tests.

**Detailed PHACOMP values (advanced section):**
- **Md_γ** — average d-orbital energy of the matrix. Lower means more
  stable solid solution. Typical Ni-base superalloys: 0.86 - 0.93.
- **Bo_γ** — average bond order. Higher means stronger metallic bonding.
- **Nv_γ** — electron vacancy number. Alternative TCP indicator.
- **f_γ'** — estimated volume fraction of the strengthening γ' phase.
  CMSX-4 has ~0.70, IN718 has ~0.20.
- **ρ** — estimated density.
                """
            ).classes("text-sm")

        # ─── Bo-Md Diagram ───────────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            with ui.row().classes("items-center"):
                ui.icon("scatter_plot", size="2em").classes("text-blue-600 q-mr-sm")
                ui.label("Bo-Md Diagram").classes("text-lg text-weight-bold")

            ui.markdown(
                """
**Purpose:** see all reference alloys and your custom alloys on a single
chart that summarizes their high-temperature behavior.

**How to read:**

- **Each dot is one alloy.** Hover over any dot to see its name and metrics.
- **Color** = maximum service temperature. Blue = lower (~700-900°C),
  green = medium (~900-1000°C), orange = high (~1000-1100°C),
  red = extreme (above 1100°C).
- **Horizontal position** = stability of the matrix. Further left = more
  stable (less likely to develop brittle phases).
- **Vertical position** = bond strength. Further up = harder to deform at
  high temperature.
- **Yellow dashed box** = the empirical "sweet spot" where successful
  commercial superalloys cluster. Compositions inside this region tend
  to balance strength, stability, and oxidation resistance well.
- **Black star** = pure nickel reference point.
- **Blue stars** = your custom alloys saved from the Composition Checker.

**Why this is useful:** you can immediately see whether your new candidate
alloy is in the same region as proven commercial alloys. If it's outside
the sweet spot, that's a warning sign worth investigating before doing any
expensive trials.
                """
            ).classes("text-sm")

        # ─── Alloy Database ──────────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            with ui.row().classes("items-center"):
                ui.icon("storage", size="2em").classes("text-blue-600 q-mr-sm")
                ui.label("Alloy Database").classes("text-lg text-weight-bold")

            ui.markdown(
                """
**Purpose:** browse the full catalog of reference alloys, including any
custom alloys you've saved.

**How to use:**

1. Use the filter row at the top to narrow down the list:
   - **Search by name** — type any part of the alloy designation
     (e.g. "CMSX", "ЖС", "Inconel")
   - **Class** — Ni-base / Co-base / Fe-Ni-base
   - **Manufacturing** — single crystal, directionally solidified,
     equiaxed, or wrought
   - **Source** — choose between curated reference alloys, your custom
     alloys, or imported alloys (from text database)
   - **Min T** — only show alloys rated for at least this temperature

2. Click **Apply filters** or **Reset** to clear them.

3. **Click any row** in the results table to load full details below the
   table. You'll see:
   - Complete composition broken down by element
   - All engineering estimates (T_max, creep, castability, manufacturing)
   - PHACOMP values
   - Estimated cost per kilogram with a breakdown showing how much each
     element contributes to the cost

4. For custom or imported alloys you've created, a **Delete** button
   appears at the bottom of the detail card. Curated reference alloys
   cannot be deleted.

**Manufacturing methods** (codes used throughout the app):

- **SC — Single Crystal:** investment cast through a crystal selector to
  produce one continuous grain. Best high-temperature performance because
  there are no grain boundaries to slide along. Used for high-pressure
  turbine blades.

- **DS — Directionally Solidified:** columnar grains aligned along the
  loading direction. Better creep than equiaxed but simpler than SC.
  Common for low-pressure turbine blades and vanes.

- **EQ — Equiaxed:** standard investment casting with random grain
  orientation. Lower-cost; usually combined with HIP (hot isostatic
  pressing) to close porosity. Used where extreme creep performance
  isn't required.

- **Wrought:** hot worked by forging, rolling, or extrusion, then heat
  treated. Used for disks, rings, sheet, and any component with low γ'
  content (under ~25 vol%).
                """
            ).classes("text-sm")

        # ─── Design Recommender ──────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            with ui.row().classes("items-center"):
                ui.icon("auto_awesome", size="2em").classes("text-blue-600 q-mr-sm")
                ui.label("Design Recommender").classes("text-lg text-weight-bold")

            ui.markdown(
                """
**Purpose:** the flagship feature. Tell AlloyForge what you need, and it
returns a ranked shortlist of alloys with strengths, weaknesses, and an
AI-written analysis citing your library.

**Inputs:**

- **Service temperature** — the operating temperature your part will see
- **Target strength** — required creep rupture strength (optional)
- **Manufacturing method** — restrict to a specific casting/forming
  process, or "any"
- **Alloy class** — Ni / Co / Fe-Ni base, or "any"
- **Max cost per kg** — budget ceiling (optional)
- **Notes** — free text describing the application, environment,
  expected service life. The AI uses this for context.

**Outputs (per candidate):**

- **Score 0-100** — composite ranking
- **Strengths** — what makes this alloy a good fit
- **Concerns** — known limitations
- **Key metrics** — T_max, cost, Md_γ, TCP risk
- **View full details** — opens a dialog with the complete composition,
  PHACOMP, and cost breakdown

**AI Trade-off Analysis:**
After ranking, an AI assistant writes a 200-300 word summary discussing
the top 2-3 candidates side-by-side. It cites specific pages from your
indexed library where supporting evidence appears.

**Note:** the AI summary requires an active connection to the AI service.
If the service is unavailable, you'll still see the ranked candidates
without the written analysis.
                """
            ).classes("text-sm")

        # ─── CALPHAD Analysis ────────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            with ui.row().classes("items-center"):
                ui.icon("biotech", size="2em").classes("text-blue-600 q-mr-sm")
                ui.label("CALPHAD Analysis").classes("text-lg text-weight-bold")

            ui.markdown(
                """
**Purpose:** higher-fidelity thermodynamic calculation of which phases are
stable in your alloy at a given temperature. While the Composition Checker
uses the fast PHACOMP screening method, CALPHAD computes phase equilibria
from a thermodynamic database (TDB) and gives more accurate predictions
of γ', γ matrix, σ, μ, and other phases.

**Two analyses available:**

- **Equilibrium at temperature** — single-point calculation. Pick a
  temperature with the slider and click Calculate. Returns a pie chart of
  phase fractions plus interpretation hints (γ' fraction, TCP risk, solidus
  warnings). Takes about 3-5 seconds.

- **Phase fractions vs temperature** — series of calculations across a
  temperature range, plotted as a stacked area chart. Shows γ' solvus,
  solidus, liquidus, and any temperature-dependent phase transformations.
  Takes about 30-60 seconds depending on number of points.

**Important limitations:**

The MVP uses an open-source TDB covering only **Ni, Al, Cr, Co, Mo, W,
Ti, Ta**. Other elements (Re, Ru, Hf, Zr, B, C, Nb, V, Mn, Si, Fe) are
ignored — their effects won't appear in the results. Accuracy is ±30°C on
transition temperatures vs commercial TDBs (Thermo-Calc TCNI8, Pandat).

For final design decisions, validate with experiment or upgrade to a
commercial TDB. The CALPHAD page shows a yellow warning banner about this.

**When to use CALPHAD vs Composition Checker:**

- Start with **Composition Checker** for quick screening — instant feedback,
  works with any element.
- Use **CALPHAD Analysis** when you need to verify a candidate composition
  more rigorously, especially for predicting σ-phase formation, exact γ'
  fraction at a specific service T, or solidus/liquidus for casting design.

**Where to get better TDB files (for future expansion):**

The shipped `alloyforge_open_v1.tdb` covers Ni-Al-Cr-Co-Mo-W-Ti-Ta only. To
add support for C, B, Mn, Si, Fe, Re, Hf, Ru you'll need a richer TDB:

- **MatCalc Open Databases** (mc_fe, mc_ni) — free under Open Database License,
  cover Fe-base steels and Ni-base superalloys with Mn, Si, C, B, V, Nb, Ti.
  Download at https://www.matcalc.at/index.php/databases/open-databases
- **OpenCalphad** sample DBs (steel1.TDB, cost507R.TDB) — Bo Sundman's free
  databases for Fe-C and Cu-based systems. https://github.com/sundmanbo/opencalphad
- **richardotis/pycalphad-sandbox** on GitHub — validated TDBs for pycalphad
  including a steel database with C, Mn, Si, Mo, Cr, Ni, Fe.
- **Thermo-Calc TCNI8** (commercial, ~$10-15K/yr) — gold standard for
  Ni-superalloys with Re, Ru, Hf, Y, Zr coverage.
- **CompuTherm PanNickel** (commercial, ~$5-10K/yr) — alternative to TCNI8.

To use a different TDB: drop the file into `data/tdb/` on the VPS, then set
the `ALLOYFORGE_TDB_PATH` environment variable in `.env` to its path. Some
TDBs may need format adjustments to load with PyCalphad — test with
`/api/calphad/info` endpoint first.
                """
            ).classes("text-sm")

        # ─── Knowledge Chat ──────────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            with ui.row().classes("items-center"):
                ui.icon("forum", size="2em").classes("text-blue-600 q-mr-sm")
                ui.label("Knowledge Chat").classes("text-lg text-weight-bold")

            ui.markdown(
                """
**Purpose:** ask any question about metals and alloys and get an answer
grounded in your indexed library.

**Coverage:** the knowledge base is not limited to heat-resistant superalloys.
It also contains information on a wide range of metals and alloys from
European, CIS (GOST), Korean (KS), Japanese (JIS), and US (AISI/SAE/ASTM/UNS)
standards — including stainless and corrosion-resistant steels, copper alloys,
brazing/welding/soldering alloys, precision alloys, tool steels, structural
alloys, and more.

**How it works:**

1. Your question is matched against passages from your books using
   semantic search (multilingual — both English and Russian work).
2. The most relevant passages are sent to the AI assistant along with
   your question.
3. The AI writes an answer with inline citations to specific books and
   pages.
4. The full retrieved passages are shown below the answer so you can
   verify the answer against the original source.

**Tips for good questions:**

- Be specific. "What is the typical f_γ' for CMSX-4?" works better than
  "Tell me about superalloys".
- Reference specific alloys, terms, or phenomena where possible.
- For complex questions, break them into smaller steps.

**Limitations:**

- The system only knows what's in the indexed books. If you ask about
  something not covered, the answer will say so.
- Quality depends on how cleanly your books were scanned and processed.
- It's a research tool, not a substitute for engineering judgment.
                """
            ).classes("text-sm")

        # ─── Adding alloys ───────────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            with ui.row().classes("items-center"):
                ui.icon("library_add", size="2em").classes("text-amber-600 q-mr-sm")
                ui.label("Adding your own alloys").classes("text-lg text-weight-bold")

            ui.markdown(
                """
You can add alloys to the database directly from the Composition Checker:

1. Open the **Composition Checker** page.
2. Enter a composition (or load a preset and modify it).
3. When the engineering estimates look right, click **Save as new alloy**.
4. In the dialog:
   - Type a unique designation (e.g. "MyAlloy-Re5", "Experimental-001")
   - Add notes describing the purpose or origin
   - Optionally enter your name as the creator
5. Click **Save**.

Your alloy now appears:
- In the Alloy Database (filter by Source = Custom)
- On the Bo-Md Diagram as a blue star
- As a candidate in the Design Recommender

If you change your mind, you can delete custom alloys from the Alloy
Database detail panel. Curated reference alloys cannot be deleted.
                """
            ).classes("text-sm")

        # ─── Disclaimer ──────────────────────────────────────────────────
        with ui.card().classes("w-full bg-amber-50"):
            with ui.row().classes("items-center"):
                ui.icon("warning_amber", size="2em").classes("text-amber-700 q-mr-sm")
                ui.label("Important disclaimer").classes("text-lg text-weight-bold")

            ui.markdown(
                """
AlloyForge is a **research and screening tool**. It is not a substitute
for experimental validation or formal qualification. The estimated
properties (max service temperature, creep strength, castability) are
computed from regression models with typical accuracy of ±80-150°C on
temperature and ±25% on strength.

PHACOMP and the d-electrons concept are semi-empirical methods: they
identify likely problem compositions but do not guarantee performance.

Before committing to any alloy for a critical application:

- Validate predictions with CALPHAD phase equilibrium calculations
- Conduct experimental microstructure characterization (SEM, APT)
- Perform mechanical testing under realistic service conditions
- Consult relevant standards and certification requirements
                """
            ).classes("text-sm")
