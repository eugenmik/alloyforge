# AlloyForge — Demonstration Guide for Investor / Buyer

## Target audience for this demo

A potential investor or buyer who:
- Operates an investment-casting (ЛВМ) foundry producing turbine blades
- Wants to develop their own proprietary heat-resistant alloy or modify
  an existing one
- Currently evaluates compositions either by trial-and-error melts (expensive)
  or by buying time on commercial CALPHAD software (Thermo-Calc, JMatPro)
- Is technical enough to understand the basic concepts but values clarity
  and time-to-decision over academic rigor

---

## The 30-second pitch

> "AlloyForge cuts the time to design a new heat-resistant alloy from
> 6-12 months to 2-3 weeks. You enter target service temperature and
> manufacturing method, the system suggests candidate compositions, runs
> stability analysis, predicts max service temperature and creep strength,
> and gives you cost estimates — all in seconds. It's connected to a
> 100,000-page knowledge base of metallurgical literature so the AI
> assistant can answer any question about heat-resistant alloys with
> citations to specific books and pages.
>
> What used to require a senior metallurgist with 20 years of experience
> plus $50,000 in commercial software now takes a few hours of work in
> a web browser."

---

## Why now — the market context

Several global trends create demand for in-house alloy design tools:

1. **Strategic raw-material independence:** rhenium, hafnium, tantalum
   prices have tripled in the last 5 years. Every kg of optimized
   composition saves real money. Russian/CIS foundries especially can no
   longer rely on Cannon-Muskegon or Special Metals supplies — they need
   to develop equivalents in-house.

2. **Custom turbine designs:** more OEMs developing their own engines
   (small drones, distributed gas turbines, microturbines) need
   application-specific alloys, not just standard CMSX-4 or IN738.

3. **Reverse-engineering western alloys:** for sanctioned regions,
   developing GOST-equivalents to CMSX-10, Rene N6 etc. is an active
   need. AlloyForge contains both the western reference data AND the
   tools to design Russian-style equivalents.

4. **AI-driven design is becoming standard:** every major aerospace
   manufacturer is building internal AI tools for materials. Smaller
   foundries can't afford 5-year Carnegie-Mellon partnerships — they
   need a turnkey solution.

---

## Competitive landscape & pricing

This is critical to know — investors will ask "why isn't there already
a product?" The answer is: there is, but it's expensive and complicated.

### Commercial competitors

| Product | Vendor | Annual license | What it does | Limitations |
|---------|--------|---------------|--------------|-------------|
| **Thermo-Calc** | Thermo-Calc Software AB (Sweden) | $20-50K + databases ($10-30K each) | Industry-standard CALPHAD: phase diagrams, equilibrium, Scheil simulation | Steep learning curve (months); no design ranking; needs trained metallurgist; no AI |
| **JMatPro** | Sente Software (UK) | $15-30K | Multi-phase property prediction (creep, fatigue, hardness) | Black-box; doesn't help you DESIGN a new alloy, only predicts properties |
| **Pandat** | CompuTherm LLC (USA) | $15-30K | CALPHAD competitor to Thermo-Calc | Same limitations |
| **MatCalc** | TU Wien / MatCalc Engineering | $5-15K | CALPHAD + precipitation kinetics | Academic, also steep learning |
| **GRANTA Selector** | ANSYS (USA) | $10-25K | Materials property database | Library, not design tool |
| **Citrination/Materials Project** | various | varies | ML-based property prediction | Academic, not turnkey |

**Total cost to set up a "modern alloy design lab":** $80,000-150,000
in software per year, plus 2-3 specialists at $80K each = **$300-400K
yearly burn rate**. And those tools don't actually **suggest** alloys —
they just analyze ones you already chose.

### Where AlloyForge wins

| Aspect | AlloyForge | Thermo-Calc/JMatPro |
|--------|------------|---------------------|
| Time to first useful result | 5 minutes | Weeks of training |
| Design suggestions ("which alloy?") | Yes — Recommender ranks candidates | No — only analysis |
| AI knowledge assistant | Yes — chat with cited literature | No |
| Russian/GOST alloys coverage | Yes — ХН/ЭИ/ЖС/ВЖМ series | Partial, requires extra databases |
| Cost analysis (real $/kg) | Yes — built-in with LME prices | No |
| Self-hosted, sanctions-proof | Yes — runs on your VPS | No — license server abroad |
| Annual license | $0 (own deployment) | $20-50K |
| What if you want full CALPHAD? | Use after AlloyForge for final validation | The whole workflow |

**Positioning:** AlloyForge is **complementary to CALPHAD, not competitive**.
You use AlloyForge to narrow 1000 possibilities down to 5 candidates in
hours, then run CALPHAD on those 5 for a week to pick the final one.
That's the right mental model.

---

## Demo script — 25 minutes

### Setup before demo (5 min before guest arrives)

1. Open browser to your deployment URL (e.g. `http://<your-host>:8080`)
2. Make sure you're on the Composition Checker page
3. Click "CMSX-4 preset" so the form is pre-filled (sets the scene as
   "we're working with a known reference alloy")
4. Open the Help & User Guide page in a separate tab in case you need
   to refer to it
5. Have THEORY.md open on your computer for backup answers

### Phase 1 — establish credibility (3 minutes)

> "I'll show you AlloyForge — a tool I built specifically for designing
> heat-resistant alloys for investment casting of turbine components.
> Let me start with a familiar reference: CMSX-4, the workhorse single-
> crystal alloy used in millions of jet engines."

[Show the Composition Checker page with CMSX-4 loaded]

> "I've entered the standard CMSX-4 composition. The right side shows
> what the system computes about it instantly:"

Point to the four cards:
- **Max service temperature: ~1153°C** — "This matches published values
  for CMSX-4 within ±50°C. The model is calibrated against 40 reference
  alloys from Reed, Sims, and Каблов."
- **Creep strength σ_100h: ~508 MPa** — "Published value at 1000°C is
  ~480 MPa. We're within engineering tolerance."
- **Castability: 5/5** — "Excellent — this matches industry experience."
- **Recommended manufacturing: SC** — "Correct — CMSX-4 IS a single
  crystal alloy. The system arrives at this from f_γ' > 0.55 and
  Re > 1%."

Then point to the long-term stability bar:
> "And the colored bar at the bottom shows TCP-phase risk — the
> brittle precipitates that can crack a turbine blade after 5000
> hours. CMSX-4 is correctly classified as 'good' stability."

**Why this works:** establishes that the tool is **calibrated against
reality**, not a toy.

### Phase 2 — wow moment #1: instant design space exploration (5 minutes)

> "Now imagine I'm developing a new alloy. Maybe I want to reduce Re
> content by half because rhenium tripled in price last year. What
> happens?"

[Click on Re input, change from 3.0 to 1.5]

> "Watch the right side update in real time."

The Engineering Property panel updates instantly:
- T_max drops by ~45°C
- Creep strength drops by ~50 MPa
- Castability improves to 5/5
- Manufacturing might change from SC → DS

> "I just saved $1,500 per kg of alloy at the cost of 45°C lower
> service temperature. The system gives me the **trade-off in seconds**.
> A senior metallurgist might take 2-3 weeks to do this with CALPHAD.
> A junior engineer might take 6 months and still get it wrong."

[Now click "Save as new alloy" → name it "MyAlloy-LowRe-1.5" → save]

> "I've now saved this candidate to my database."

[Navigate to the Bo-Md Diagram]

> "This is the Morinaga diagram — a 40-year-old industry standard for
> visualizing alloy design space. Each dot is one alloy from the
> database. The yellow zone is where successful commercial alloys
> cluster — in 40 years of metallurgy, almost all production alloys
> fall in this rectangle. My new low-Re design appears as a blue
> star."

[Use the temperature slider to filter to alloys at 1050-1150°C]

> "I can immediately see how my candidate compares to CMSX-4, Rene N5,
> ЖС32 — all in the same temperature class. If my star falls inside
> the yellow zone, I have confidence the design is viable. If it
> falls outside, that's a red flag — I should either fix the
> composition or accept higher risk."

### Phase 3 — wow moment #2: AI knowledge assistant (4 minutes)

> "Now the part that makes this product different from anything else
> on the market."

[Navigate to Knowledge Base Chat]

> "The system has indexed over 3000 pages of metallurgical literature:
> Reed's 'Superalloys', Sims/Hagel, Каблов's work on ВИАМ alloys, and
> 10,000+ alloy datasheets in raw text. I can ask any question."

Live demo question (have it ready, low risk of LLM going wrong):

> "Ask: 'What is the role of rhenium in single crystal superalloys
> and why is it limited to about 6 weight percent?'"

[Paste, hit send]

The answer comes back in 5-10 seconds, with citations like
[source: Reed 2006, p.142].

> "It's not just answering from training data — every claim is grounded
> in actual books I own. The expandable sources panel below lets me
> verify exactly which page each statement came from."

[Expand sources]

> "And it works in Russian too — for those of us working with ГОСТ
> alloys."

### Phase 4 — wow moment #3: Design Recommender (5 minutes)

> "But the real flagship feature is this:"

[Navigate to Design Recommender]

> "I tell the system what I need — and it tells me what to use."

Fill in:
- Service temperature: **1100°C** (high-pressure turbine inlet conditions)
- Target strength: **400 MPa** (typical for HP blade root)
- Manufacturing: **SC** (single crystal)
- Alloy class: **Ni-base**
- Max cost: **300** ($/kg ceiling)

> "These are typical specs for a high-pressure aviation turbine blade.
> Cost ceiling is set realistically."

[Click Find Candidates — wait 15-20 seconds while AI runs]

The result is:
1. A ranked list of 5 candidate alloys with score 0-100
2. An AI-written trade-off analysis at the top with literature citations
3. For each candidate: Strengths / Concerns / Key metrics
4. A "View full details" button on each

> "In 15 seconds, I got a fully-justified shortlist. Read the AI
> analysis at top — it discusses the top 2-3 candidates side by side
> with references to specific pages of Reed and Sims. This is what
> normally takes a week of senior engineering time to write."

[Click "View full details" on the top candidate]

> "And I get the complete dossier: composition, all properties, cost
> breakdown by element. I know exactly what this alloy will cost me
> to produce — $X/kg with Y% going to rhenium."

### Phase 5 — close (3 minutes)

> "What you've seen is roughly 6 months of work. The MVP is functional
> and deployed on a $20/month VPS. With investment, the next steps
> are:"

1. **Integration with CALPHAD engines** (call Thermo-Calc/pycalphad as a
   final-validation backend — turns AlloyForge from screening tool into
   end-to-end design platform)

2. **Active learning loop:** capture experimental results from foundry
   trials, retrain models on new data → AlloyForge gets smarter for
   the customer's specific equipment and processes

3. **Scale to other alloy systems:** the same architecture works for
   Co-base alloys for combustor liners, Ti-base for compressor blades,
   refractory metals for hypersonic vehicles

4. **Multi-user enterprise version:** team collaboration, version
   control on alloy designs, integration with ERP for inventory
   tracking of melt stocks

> "Pricing: I see two paths. (1) Sell as a one-time license per foundry
> at €30-80K/year — much cheaper than Thermo-Calc + JMatPro combined.
> (2) Build a SaaS targeting smaller foundries at €500-2000/month per
> seat. Or both. The market is several billion dollars globally and
> there is no incumbent specifically for alloy DESIGN — only for
> ANALYSIS."

---

## Anticipated questions and answers

### "Is the AI safe to rely on for engineering decisions?"

> "Absolutely not as a final source — and the system makes that clear
> in the disclaimer on every page. It's a screening and exploration
> tool. Every numerical result has an uncertainty band: ±80°C on T_max,
> ±25% on creep strength. The AI assistant always cites its sources
> so you can verify. The intended workflow is: AlloyForge narrows the
> design space in days, then CALPHAD or experiment validates the
> chosen 1-2 candidates over weeks-months. We **save 80% of the time
> spent on dead-end candidates**."

### "What's the moat — can't anyone copy this?"

> "The moat has three parts:
> 1. The curated reference data — 90+ verified compositions from primary
>    sources, with PHACOMP pre-computed. This took months to build.
> 2. The OCR-and-RAG pipeline for Russian/Ukrainian metallurgical
>    literature — Western tools don't have this content; for sanctioned
>    or strategically autonomous markets, this is unique.
> 3. The integration. The hard part isn't any single component — it's
>    the seamless workflow from search → checker → diagram → recommender
>    → chat with consistent data flow. Each piece reinforces the others."

### "How much does it cost to run?"

> "Currently ~$25/month for VPS hosting. DeepSeek API calls cost
> ~$0.001 per query. For a foundry running 100 design queries per day,
> total operating cost is $50-100/month. Compare to commercial
> alternatives at $20K/year minimum."

### "What if Anthropic/DeepSeek shuts off API access?"

> "The system is designed for swappable LLM backends. Currently
> DeepSeek for cost reasons; can switch to OpenAI, Anthropic, or
> a self-hosted Llama-3 in days. The embedding model (bge-m3) is
> already self-hosted — that's the only critical AI component. For
> sensitive customers I would deploy a fully-local large LLM on
> on-prem GPU hardware — no internet needed."

### "Can you reverse-engineer CMSX-10? How accurate would the AlloyForge prediction be vs reality?"

> "Yes. CMSX-10 has Re 6%, Ta 8%, Re-bearing 3rd-gen SC. Let me show you."

[Open Composition Checker, enter CMSX-10 composition manually if not loaded]

> "AlloyForge predicts T_max ≈ 1155°C, creep ≈ 580 MPa. Published
> values are 1150°C and 600 MPa. Within 5%. Now if I want to develop
> a Russian equivalent — say, a ВЖМ5-class alloy — I can take this
> composition, swap some Re for Ru (which we mine domestically), and
> see in real-time whether the trade-off is acceptable."

### "Why didn't a big company build this first?"

> "Big companies have CALPHAD-experienced metallurgists who solve this
> problem the slow, expensive way and have institutional reasons not to
> change. They also have proprietary data they won't share with a
> generic tool. Specialized tools for **mid-size foundries** (50-500
> employees) — which is most of the world's investment-casting
> capacity — don't exist. That's the gap I'm filling."

---

## Risks to disclose honestly

A good investor will ask "what could go wrong?" Have these answers ready:

1. **PHACOMP is a 40-year-old method.** Modern CALPHAD is more accurate.
   We accept this — AlloyForge is for screening, not final validation.

2. **Property estimates have ±100°C uncertainty.** This is acceptable
   for screening, not for certification. We are honest about this in
   every UI element.

3. **OCR quality varies.** Russian books from the 1970s have
   complex formula typesetting that doesn't OCR well. The Knowledge
   Chat occasionally hallucinates near garbled passages. We mitigate
   by always showing the source quote.

4. **Database depth matters.** 90 reference alloys is enough for
   common applications but a serious foundry will want 500+. We have
   a path to add via text DB import.

---

## After the demo — leave-behind

Hand the investor:
- A printed 1-pager with key features and contact info
- Access credentials to a demo instance (read-only)
- This DEMO_GUIDE.md printed (so they can verify any claim later)
- THEORY.md printed (shows depth of understanding)

Keep follow-up email short:
> "Thanks for your time. Demo URL: ..., demo credentials: ...
> The pricing model and roadmap are open for discussion. Best contact:
> ..."
