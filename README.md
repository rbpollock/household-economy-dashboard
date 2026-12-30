# The Kitchen-Table Economy — live dashboard

**Live:** https://household-dashboard-lake.vercel.app  
**Repo:** https://github.com/rbpollock/household-economy-dashboard

A local, data-connected version of the household-economy dashboard. It pulls live U.S. inflation, energy, ride-share and macro data from the BLS public API and FRED, caches the raw series on disk, and renders everything in a single-page dashboard.

## Run

```bash
cd /home/service/household-dashboard
python3 server.py
# open http://127.0.0.1:8770
```

No API keys, no pip installs. Requires `python3` and `curl` (the server shells out to `curl` for FRED/BLS because the sandbox's Python TLS client times out on FRED).

## Tailscale Serve

The dashboard is also exposed to the tailnet on HTTPS port 8444:

```bash
tailscale serve --bg --https=8444 http://127.0.0.1:8770
# https://irl-server-01.tail50e51f.ts.net:8444/
```

- `tailscale serve status` shows both this and the existing 8443 service.
- `tailscale serve --https=8444 off` removes only the 8444 proxy.
- This is tailnet-only (not `tailscale funnel`), so it is not exposed to the public internet.

## GitHub + Vercel

The project is Vercel-ready with no build step:

- Static pages: `index.html` (illustrated story landing at `/` and `/story`), `intro.html` (World Localization Day intro at `/intro`), `dashboard.html` (`/dashboard`), `transition.html` (`/transition`), `v2.html` (`/v2`), `localization.html` (`/localization`).
- Live API: `api/data.py`, a Vercel Python Function mapped to `/api/data`. It reuses `api/server_core.py` (a copy of `server.py` with `/tmp` cache paths for the serverless filesystem) and bundles `api/fallback_raw.json` as a last-good snapshot.
- `vercel.json` sets the `/dashboard`, `/intro`, `/story`, `/transition`, `/v2` and `/localization` rewrites and the function memory/duration.
- `vercel.json` function `includeFiles` keeps the fallback snapshot in the bundle.

Deploy with the Vercel CLI:

```bash
npm i -g vercel
vercel
vercel --prod
```

Or connect the GitHub repo to Vercel; every push to the production branch redeploys.

Notes:
- The Python function tries live BLS/FRED fetches. If the serverless runtime cannot reach them or times out, it merges the last-good snapshot and returns `errors`/`stale` so the page flags PARTIAL/STALE rather than breaking.
- Vercel's filesystem is read-only; `api/server_core.py` writes caches to `/tmp`. Edge caching is set by `Cache-Control: s-maxage=3600, stale-while-revalidate=86400`.
- Local development still uses `python3 server.py` on port 8770.

## What is live

| Section | Series | Source | Refresh |
|---|---|---|---|
| Inflation | CPI-U NSA: all items, core, food at home, energy, shelter, private transport, intracity transport, gasoline, electricity, utility gas | BLS API `CUUR0000…` | BLS cached 6h, 2019–present |
| Energy | Weekly regular gasoline; electricity per kWh; utility gas per therm; WTI crude | FRED `GASREGW`, `APU000072610`, `APU000072620`, `DCOILWTICO` | hourly |
| Ride-sharing | CPI intracity transportation (includes taxi, ride-share, mass transit) + Gridwise Q3 2026 platform data | BLS API `CUUR0000SETG03`; Gridwise | CPI cached 6h; Gridwise static latest quarter |
| Kitchen-table prices | 16 BLS average-price series (eggs, milk, bread, beef, chicken, bacon, cheddar, coffee, bananas, tomatoes, flour, sugar, gasoline, electricity, utility gas) | FRED `APU…` | hourly |
| Macro board | Unemployment, payrolls, PCE, core PCE, revolving credit, bank card delinquency, consumer sentiment, real GDP, real wages | FRED | hourly |
| Stress board | 401(k) hardship withdrawals, BNPL groceries, food banks, missing meals, food insecurity, credit card debt, auto repossessions, dining out, young adults at home, egg index | Vanguard / LendingTree / CNBC / NY Fed / USDA / Gallup / SHED / CURepossession | latest published (annual/survey); 3 rows live-filled |

## Transition model

The `/transition` page is an interactive household-budget model of a sharing and cooperative economy. It is illustrative, not a forecast.

- Baseline: BLS Consumer Expenditure Survey 2025 average consumer unit ($81,905/yr), with live saving-rate, CPI and gasoline baselines pulled from `/api/data`.
- Levers: housing co-ops/CLTs, shared rides / car-light households, food co-ops, shared solar/wind, rooftop solar + storage, electric vehicles, community broadband / phone / email / cloud, tool libraries, care co-ops, credit unions, worker co-ops; plus transition year (2026–2050), trust index (0–100), trust feedback (0–100%), governance/time cost (0–30%), subscription cancellation share, monthly subscription spend (default $111/mo per CNET 2026; C+R itemized $219/mo), and policy guarantees.
- Presets: Today 2026, Pilot 2030, Diffusion 2045, Co-op majority 2050, Max sharing 2050, Platform co-op swap, Community take-off 2030, 2-year max 2028, 2028 food+housing 90. The earlier one-off demos (High-trust 2040, Subs off, 80% shared rides, Subs off + 80% rides, Food co-op + mutual aid) were removed to keep the scenario row focused; those states are still reachable through the sliders.
- Reference outputs: Co-op majority 2050 = $6,323/yr, 11.3% saving rate, 2.6% hardship, 34.8/100 wellbeing gain; Max sharing 2050 = $10,112/yr, 15.6% saving rate, 1.6% hardship, 52.3/100 wellbeing; Community take-off 2030 = $6,319/yr, 11.3% saving rate, 2.6% hardship, 48.2/100 wellbeing. 2-year max 2028 (all slider bounds) = $12,879/yr, 18.7% saving rate, 1.1% hardship, 75.4/100 wellbeing — the 2028 ceiling without policy guarantees; communications spend $1,638 (from $2,100; saving $462); conservative community value $3,374; high-end market replacement $32,053; high-end multiplier 9.5×; local spending $29,640 (40.4% local vs 27.7% baseline; non-local leakage $43,762; +$6,913 localized). At food localization 100% (food 80% local), local spending is $32,690 (44.5% local; leakage $40,711). 2028 food+housing 90 (food floor 100%, housing guarantee 67%) = food 90.0, housing 90.0, overall 89.8 (rounds to 90), $12,879 cash; total cash-equivalent $16,252; community $3,374; high-end $32,053; wellbeing-equivalent $2,095; time-bank purchasing power $31,200.
- “80% shared rides” sets the share of households going car-light via shared rides, car clubs or transit to 80%. It is not the same as taking 80% more ride-hail trips while keeping a car — that raises costs (about +$1,920/yr for a household spending $200/mo on ride-hail).
- Platform co-ops: a share of subscription spend can be redirected to member-owned services (e.g., irl.coop) at a chosen price ratio; the page shows household cash freed, community-retained value (co-op spend × 80%) and combined value separately.
- Mutual aid feedback: food co-op participation adds up to 25 points of effective mutual aid reach; food insecurity falls with both. Even at 100% food co-op + 100% mutual aid reach the model lands near 9.2% — food insecurity is income-driven, not just a grocery-price problem.
- Time bank: participation, hours/week, local value/hour and redeemable share produce time-bank hours/year and local purchasing power (not cash).
- Wellbeing gain index: weighted composite of nine 0–100 gains vs the 2026 baseline (food security, housing stability, financial resilience, savings buffer, mutual aid reach, trust, time-bank activity, clean energy, EV adoption); equal weights by default, with adjustable weights and Equal / Needs-based / Target-fit 90 presets. The page also charts the path to 2035.
- Adoption controls: transition year, midpoint year, diffusion speed, trust, governance/time cost.
- Housing stability: 0–100 relative gain = 0.5 × cost-burden gain + 0.3 × tenure-security gain + 0.2 × cost-volatility gain; participants assumed 85% lower exit risk and 60% lower cost volatility.
- Outputs: net annual household gain, saving rate, credit-card debt, 401(k) hardship withdrawals, housing cost burden, housing stability, gasoline and grocery spend, food insecurity, labor share and measured spending.
- Mechanics: mature participation share × logistic adoption progress × category savings rate, minus governance/time cost. Full equations and caveats are in the page’s “Model mechanics” section.
- URL: `http://127.0.0.1:8770/transition` or `https://irl-server-01.tail50e51f.ts.net:8444/transition`.

## Model verification

- **2-year ceiling:** with year 2028, adoption midpoint 2026, speed 2, trust 100, governance 0 and every target at its slider maximum, the equal-weight wellbeing gain index is **75.3/100**. At 2050 with the same bounds it is 83.1 (clean energy and EV at 100). A 90 score is not structurally reachable with equal weights.
- **Binding caps:** food security maxes around 33 (food insecurity floor ~9.2% at 100% food co-ops + 100% mutual aid); housing stability maxes around 49 (cost-burden gain is small relative to tenure/volatility); financial resilience reaches ~81 at 2028 and ~87 at 2050.
- **Reweighting:** the Target-fit 90 preset (food 5%, housing 5%, financial resilience 13%, four saturated dimensions ~19–20% each, clean energy/EV 0%) reaches ~90 at the 2028 max. A needs-based weighting (material security 55%) tops out around 64. Weights are value judgments, not estimates.
- **Fixed:** the time-bank wellbeing component now requires participation × hours/week × redeemability, rather than awarding 100 for participation alone.
- **Direct-lever assumption:** subscription, mutual aid, time-bank and trust settings are direct scenario inputs, not scaled by the adoption curve. Gating them by the 2028 progress (73%) lowers the ceiling to ~65.

## Model v2 (Transition Lab)

`/v2` is the reworked stakeholder-facing version of the transition model. It uses the standalone engine `model.js` (pure functions, no dependencies) and adds:

- **Stakeholder views:** Household, Organizer, Policymaker, Funder, Researcher, Skeptic — one engine, different decisions.
- **Shareable scenarios:** the full scenario (levers, weights, year, trust, governance) is encoded in the URL hash; copy link, embed snippet, JSON download, printable one-pager and copy summary.
- **Wellbeing crosswalk:** maps the nine transition dimensions to OECD How's Life domains, with explicit gaps (health, education, jobs, personal security, subjective wellbeing).
- **Absolute thresholds:** food insecurity, housing burden, hardship, saving rate, clean energy, EV adoption and time-bank hours — relative gain can hide absolute deprivation.
- **Clean energy layer:** shared solar/wind, rooftop solar + storage and EV adoption as levers and wellbeing dimensions.
- **Reweighting panel:** equal, needs-based and target-fit-90 presets plus per-dimension weight sliders.
- **Community connection value:** a separate cash-equivalent account. Core basket $1,360 (workshops, cultural events, land access, discounted goods, crafts, support networks, emergency mutual aid, pet sitting/basic support) plus extended basket $2,988 (neighbor labor / shared work $2,500 — 100 hrs × $25 for wood, repairs, yard, snow, planning; peer credit $63; planning/advice $225; gardening produce $200), scaled by a connection intensity derived from mutual aid, time bank, food/care/housing co-ops and trust. Not added to saving rate, debt or hardship; excludes time-bank credits from the core basket. Separate WELLBY satellite values reduced loneliness/mental-health strain at connection × 0.15 life-satisfaction points × $18,000 per WELLBY, and is explicitly not cash. A high-end market replacement lens adds childcare, eldercare, behavioral health, local health access, emergency trust, peer credit, neighbor labor (100 hrs × $50), social/cultural events and entertainment, workshops, crafts/garden, organic networking/matchmaking, business/cooperative advising and strategic planning ($41,312 full connection; ~9.5× the conservative basket; shown separately, not in the conservative total). Time-bank purchasing power and community-retained platform value are shown separately too.
- **Communications infrastructure:** a new target lever for community/municipal broadband, phone, email and cloud storage. Baseline $2,100/yr (internet $780, phone $1,080, email/cloud $240); 30% savings at full participation; included in cooperative gross, governance cost and measured spending; separate from subscription cancellation. Cost metric shown in Household view and summary.
- **Local economy lens:** local vs non-local spending shares by sector (housing, utilities, food, transport, household operations, furnishings, communications and other), showing local dollars, local share, corporate/non-local leakage and the localization shift. A **food localization** lever (0–100%) lets you test 75–80% local food: 100% targets 80% local food share; at 0% food remains ~30% local at the 2028 max. Uses illustrative baseline and cooperative local-share assumptions; not a supply-chain model. 75–80% local food is a scenario assumption, not a universal feasibility finding — dense metros, arid regions, cold climates, islands and low-income areas face land, water, season, processing and affordability constraints.
- **Trust feedback:** an endogenous-trust lever (0–100%) so earlier successful participation can lift trust and shift the adoption curve earlier; solved as a fixed point for each year. Default 0% preserves the original exogenous-trust path. The year slider is labeled **Scenario year** because it selects the evaluation year; adoption timing is set by midpoint, speed and trust.
- **Policy guarantees:** direct, non-adoption-gated levers for a food/income floor (0–100%; calibrated so 100% brings the 2028 max food-security score to 90) and a housing security guarantee (0–100%; calibrated so 67% brings the 2028 max housing-stability score to 90). Fiscal cost, eligibility and benefit cliffs are not modeled. New preset: **2028 food+housing 90**.
- **Framework notes:** ONS4/Cantril, WELLBY, GNH, Doughnut, OPHI/MPI, CFPB, USDA FIES, OECD trust, ICA principles, SDGs.

The classic `/transition` page remains for comparison. Both pages share the same household cost-stack assumptions.

## How it works

- `server.py` — HTTP server + `/api/data` JSON endpoint. Fetches BLS in one batched POST (10 series, 2019–2026) and FRED CSVs in parallel with `curl`, merges with the last good cache, computes year-over-year changes, 2019-indexed series and the payload, and writes `cache.json`.
- `index.html` — the `/` illustrated scroll narrative (also `/story`): five scenes (kitchen table, cooperation, community value, local ownership, action), generated woodcut/screenprint illustrations with diverse multigenerational households and neighbors in `assets/illustrations/`, a top-of-page vertical Sankey money-flow diagram with a fluid localization slider (baseline 27.7% local → stretch 91.1% local), dial movement starting on the first scroll, sticky trigger after the header paragraph, entire Sankey grouping (diagram, meter and dial) sticky with page scroll locked until 100%, five intermediate spending categories (food, housing, energy, communications, other spending), shared 270px Sankey/wellbeing-meter height (meter shrunk 25%), filled ribbons whose widths match their source boxes and terminate horizontally at target-box edges, expanded household box and output labels, a vertical wellbeing meter with focus-area keywords, dynamic sector nodes and income sources (corporate employers shrink as local employer/co-op income grows), fixed Sankey grouping with spacer, sticky art on desktop and mobile that shrinks on narrow screens, clip-path reveals, scroll-driven parallax and scene changes, and reduced-motion support. `assets/illustrations/README.md` lists the illustration briefs and stock-search alternatives.
- `intro.html` — the `/intro` World Localization Day page: localization framing, why localization matters, quotations with attribution and links, highlights of the model pages, and action links. No framework, no CDN.
- `dashboard.html` — the `/dashboard` live dashboard. Fetches `/api/data` on load, renders SVG/HTML charts, supports hover tooltips on the line chart, clickable legend toggles, a Refresh button, and hourly auto-refresh. Loading spinner and explanatory loading state; browser-local cached snapshot renders immediately on repeat visits, marked cached/stale while live data refreshes in the background.
- `transition.html` — the classic `/transition` model page. Pure client-side; it reads `/api/data` for live baselines and recomputes the budget model on every slider move.
- `v2.html` — the `/v2` Transition Lab. Uses `model.js`; adds stakeholder tabs, URL-encoded scenarios, share/export, thresholds, crosswalk and reweighting. `theme.css` is shared styling for v2.
- `localization.html` — the `/localization` Zero Leakage lab. Uses `model.js`; interactive sector-by-sector planner for local replacement effort, maximum feasible local shares, difficulty ratings, hard limits, creative replacements and residual leakage. Includes the three definitions of zero leakage (ownership, supply chain, no large-corporate suppliers), a **traditional/herbal medicine** card (local apothecaries, medicinal herbs, traditional practitioners and the limits of entheogenic plants), finance/payment-rail alternatives (crypto, cash apps, platform co-ops), local biodiesel from waste oils/cover crops, and a **90% stretch scenario** showing what local shares would be required (housing 98%, utilities 95%, food 90%, transport 85%, household operations 95%, furnishings 85%, communications 85%, other 90%) and what residual remains (≈91.3% local, $6,389 leakage at the 2028 food+housing 90 scenario).
- `og-image.png` / `og-landing.png` — 1200×630 Open Graph/Twitter share cards served at `/og-image.png` and `/og-landing.png`; the story uses `og-image.png`, the intro uses `og-landing.png`, with page-specific title/description and absolute `og:url`/`og:image` metadata.
- `theme.css` — shared styling for v2/localization.
- `model.js` — canonical v2.12 engine: baseline budget, levers, presets, weights, logistic adoption path, trust feedback, community-connection value, local-economy lens, high-end replacement lens, policy guarantees, communications infrastructure and WELLBY satellite, and `compute(state, year)`. No dependencies; usable in a browser or Node.
- `cache.json` — last successful raw pull. TTL is 1 hour for FRED; BLS series live in `bls_cache.json` with a 6-hour TTL. `?refresh=1` (the Refresh button) forces a new pull.
- `fallback_raw.json` — raw series snapshot committed alongside the server, used if the first fetch fails and no cache exists.
- BLS API v1 allows 25 queries/day. The dashboard makes at most one batched BLS call every six hours, so automatic refreshes stay far below the cap; manual refreshes only call BLS if the 6-hour cache is stale.

## Caveats

- “Intracity transportation” is the closest official CPI proxy for ride-share, but it also includes taxis and mass transit. Gridwise is platform-level and quarterly.
- Stress-board rows have different vintages (USDA 2024, SHED 2025, Vanguard 2025 plan year, Gallup Jul 2026, etc.); the table shows the status/date next to each row.
- The tallies and the stress-gap comparisons are descriptive, not a statistical index.
- The FRED/BLS endpoints are public but can rate-limit or change; a failed refresh keeps the last good cache and flags the page PARTIAL/STALE.
