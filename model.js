/* Kitchen-Table Economy — Transition Model engine v2
   Pure, dependency-free household cost-stack model. All values are illustrative.
   Exposes window.TransitionModel in the browser and module.exports in Node. */
(function (root) {
  "use strict";

  const VERSION = "2.12";

  const BASE = {
    total: 81905,
    income: 110847,
    afterTax: 88678,
    shelter: 17626,
    utilities: 4931,
    householdOps: 2034,
    furnishings: 2355,
    foodHome: 6491,
    vehiclePurchase: 5023,
    gasoline: 2503,
    otherVehicle: 4765,
    communications: 2100,
    savingRate: 4.2,
    creditCardDebt: 9350,
    hardship: 6.0,
    foodInsecurity: 13.7,
    laborShare: 52.8,
    subMonthly: 111
  };

  const LEVERS = [
    { key: "housing", label: "Housing co-ops / CLTs", max: 60, def: 20, sub: "25% lower shelter cost · share of households" },
    { key: "transport", label: "Shared rides / car-light households", max: 100, def: 25, sub: "35% lower private vehicle costs · share of households" },
    { key: "food", label: "Food co-ops / buying clubs", max: 60, def: 20, sub: "12% lower grocery spend · share of households" },
    { key: "energy", label: "Shared solar / wind", max: 100, def: 25, sub: "15% lower utility bills · share of households (community solar or wind shares)" },
    { key: "rooftop", label: "Rooftop solar + storage", max: 50, def: 10, sub: "25% lower utilities · owner-occupied share; adds resilience" },
    { key: "ev", label: "Electric vehicles", max: 100, def: 15, sub: "60% lower fuel + 20% lower maintenance · share of households" },
    { key: "comms", label: "Community broadband / phone / email / cloud", max: 100, def: 20, sub: "30% lower communications spend · share of households (internet, phone, email, cloud storage)" },
    { key: "durables", label: "Tool / appliance libraries", max: 60, def: 20, sub: "20% lower furnishings spend · share of households" },
    { key: "care", label: "Care co-ops", max: 60, def: 15, sub: "30% lower household-operations spend · share of households" },
    { key: "finance", label: "Credit unions / cooperative finance", max: 80, def: 30, sub: "8-pt lower APR on card balances · share of indebted households" },
    { key: "worker", label: "Worker cooperatives", max: 40, def: 10, sub: "5% wage premium · share of workers" }
  ];

  const WEIGHT_META = {
    food: "Food security", housing: "Housing stability", finance: "Financial resilience",
    saving: "Savings buffer", community: "Mutual aid reach", trust: "Trust index gain",
    time: "Time-bank activity", clean: "Clean energy (solar/wind)", ev: "EV adoption"
  };

  const WEIGHT_PRESETS = {
    equal: { label: "Equal", weights: { food: 10, housing: 10, finance: 10, saving: 10, community: 10, trust: 10, time: 10, clean: 10, ev: 10 } },
    needs: { label: "Needs-based", weights: { food: 20, housing: 20, finance: 15, saving: 10, community: 10, trust: 10, time: 5, clean: 5, ev: 5 } },
    target90: { label: "Target-fit 90", weights: { food: 5, housing: 5, finance: 13, saving: 19, community: 19, trust: 19, time: 20, clean: 0, ev: 0 } }
  };

  // Cash-equivalent annual value of community connection for a fully connected
  // household. Conservative replacement-cost basket; time-bank credits are
  // already valued separately and are excluded here to avoid double counting.
  const COMMUNITY_BASKET = [
    { key: "workshops", label: "Skills workshops / teach-ins", value: 200, note: "4 sessions/yr × $50 avoided course fee" },
    { key: "culture", label: "Cultural events", value: 90, note: "6 events/yr × $15 comparable admission" },
    { key: "land", label: "Land access / community garden", value: 250, note: "plot or land-share rent avoided" },
    { key: "goods", label: "Discounted high-quality goods", value: 150, note: "member discount vs market price" },
    { key: "crafts", label: "Crafting products", value: 100, note: "replacement cost of handmade goods" },
    { key: "support", label: "Support networks / respite", value: 200, note: "10 hrs × $20 informal support equivalent" },
    { key: "emergency", label: "Emergency services / mutual aid", value: 120, note: "expected crisis support, not insurance" },
    { key: "pet", label: "Pet sitting / basic household support", value: 250, note: "10 days × $25 sitter equivalent" }
  ];

  // Extended community value: shared production, peer liquidity and advice.
  // These are incremental to the core basket but overlap with time-bank credits,
  // credit-union savings and care co-ops; audit before fiscal use.
  const EXTENDED_COMMUNITY_BASKET = [
    { key: "sharedwork", label: "Neighbor labor / shared work (wood, repairs, yard, snow, planning)", value: 2500, note: "100 hrs/yr × $25 local labor equivalent; separate from time-bank credits" },
    { key: "peercredit", label: "Peer credit / small-dollar borrowing", value: 63, note: "50% of connected households borrow $500 at an 18% APR spread + $35 fees avoided" },
    { key: "advice", label: "Planning, advice and referral", value: 225, note: "3 hrs/yr × $75 advice equivalent" },
    { key: "garden", label: "Gardening produce", value: 200, note: "plot produce value, separate from land rent" }
  ];

  // High-end market replacement lens: what a household would pay to buy
  // comparable care, trust, health and shared-work services commercially.
  // Not part of the conservative cash-equivalent total; an upper-bound lens.
  const HIGH_END_BASKET = [
    { key: "childcare", label: "Childcare / after-school care", value: 10400, note: "8 hrs/wk × $25 × 52" },
    { key: "eldercare", label: "Eldercare / home help", value: 13312, note: "8 hrs/wk × $32 × 52" },
    { key: "emergency", label: "Emergency help and trust fund", value: 1000, note: "expected crisis support and liquidity" },
    { key: "peercredit", label: "Peer credit / small-dollar borrowing", value: 500, note: "interest and fees avoided; option value" },
    { key: "mentalhealth", label: "Mental health and loneliness support", value: 3000, note: "counseling, prevention and avoided care" },
    { key: "localhealth", label: "Local health care access", value: 1500, note: "navigation, prevention and local capacity" },
    { key: "sharedwork", label: "Neighbor labor / shared work (wood, repairs, yard, snow)", value: 5000, note: "100 hrs/yr × $50 contractor equivalent" },
    { key: "advice", label: "Household advice, planning and legal help", value: 600, note: "6 hrs/yr × $100 professional equivalent" },
    { key: "networking", label: "Organic networking / matchmaking", value: 1200, note: "12 events × $50 + 2 conferences × $300; replaces paid networking groups, associations and masterminds" },
    { key: "coopadvising", label: "Business / cooperative advising", value: 1800, note: "12 hrs/yr × $150 consultant equivalent" },
    { key: "strategic", label: "Strategic planning for small businesses working together", value: 1200, note: "8 hrs/yr × $150 facilitation equivalent" },
    { key: "events", label: "Social / cultural events and entertainment", value: 800, note: "20 events/yr × $30 + 4 festivals × $50" },
    { key: "workshops", label: "Skills workshops / teach-ins", value: 400, note: "8 sessions/yr × $50" },
    { key: "crafts", label: "Crafts, materials and garden", value: 200, note: "materials and produce" },
    { key: "pet", label: "Pet sitting / basic household support", value: 400, note: "sitter and basic-support equivalent" }
  ];

  // WELLBY satellite: social connection -> life-satisfaction gain -> value.
  // Illustrative only; not cash and not part of the cash-equivalent total.
  const WELLBY = { lifeSatisfactionGain: 0.15, valuePerWellby: 18000 };

  // Policy guarantee: at 100% ("full food-security floor") this adds enough
  // log-reduction to bring the 2028 max food score to 90. Not adoption-gated;
  // it represents an income/benefit floor, not a co-op participation target.
  const FOOD_GUARANTEE_LOG_EFFECT = 1.9866;

  const PRESETS = {
    today: { label: "Today 2026", year: 2026, trust: 30, gov: 15, targets: { housing: 0, transport: 0, food: 0, energy: 0, rooftop: 0, ev: 0, comms: 0, durables: 0, care: 0, finance: 0, worker: 0 } },
    pilot: { label: "Pilot 2030", year: 2030, trust: 40, gov: 15, targets: { housing: 5, transport: 8, food: 6, energy: 8, rooftop: 3, ev: 5, comms: 8, durables: 6, care: 4, finance: 15, worker: 3 } },
    diffusion: { label: "Diffusion 2045", year: 2045, trust: 55, gov: 15, targets: { housing: 20, transport: 25, food: 20, energy: 25, rooftop: 10, ev: 15, comms: 20, durables: 20, care: 15, finance: 30, worker: 10 } },
    majority: { label: "Co-op majority 2050", year: 2050, trust: 70, gov: 15, targets: { housing: 40, transport: 50, food: 40, energy: 50, rooftop: 25, ev: 40, comms: 40, durables: 40, care: 30, finance: 60, worker: 20 } },
    max: { label: "Max sharing 2050", year: 2050, trust: 75, gov: 15, subShare: 0, subMonthly: 111, targets: { housing: 60, transport: 80, food: 50, energy: 100, rooftop: 50, ev: 80, comms: 100, durables: 50, care: 40, finance: 80, worker: 30 } },
    platform: { label: "Platform co-op swap", year: 2026, trust: 30, gov: 15, subShare: 100, subMonthly: 111, coopShare: 100, coopPrice: 70, targets: { housing: 0, transport: 0, food: 0, energy: 0, rooftop: 0, ev: 0, comms: 0, durables: 0, care: 0, finance: 0, worker: 0 } },
    community: { label: "Community take-off 2030", year: 2030, midYear: 2028, speed: 2.5, trust: 75, gov: 8, subShare: 100, subMonthly: 111, coopShare: 100, coopPrice: 70, mutualAid: 70, timeShare: 70, timeHours: 10, timeValue: 18, timeRedeem: 70, targets: { housing: 40, transport: 60, food: 80, energy: 40, rooftop: 20, ev: 40, comms: 40, durables: 40, care: 50, finance: 50, worker: 20 } },
    max2y: { label: "2-year max 2028", year: 2028, midYear: 2026, speed: 2, trust: 100, gov: 0, subShare: 100, subMonthly: 250, coopShare: 0, coopPrice: 50, mutualAid: 100, timeShare: 100, timeHours: 20, timeValue: 30, timeRedeem: 100, targets: { housing: 60, transport: 100, food: 60, energy: 100, rooftop: 50, ev: 100, comms: 100, durables: 60, care: 60, finance: 80, worker: 40 } },
    target90fh: { label: "2028 food+housing 90", year: 2028, midYear: 2026, speed: 2, trust: 100, gov: 0, subShare: 100, subMonthly: 250, coopShare: 0, coopPrice: 50, mutualAid: 100, timeShare: 100, timeHours: 20, timeValue: 30, timeRedeem: 100, foodGuarantee: 100, housingGuarantee: 67.0, targets: { housing: 60, transport: 100, food: 60, energy: 100, rooftop: 50, ev: 100, comms: 100, durables: 60, care: 60, finance: 80, worker: 40 } }
  };

  const LOCAL_SECTORS = [
    { key: "housing", label: "Housing (shelter)", baseSpend: BASE.shelter, baseShare: 0.30, coopShare: 0.75, lever: "housing" },
    { key: "utilities", label: "Utilities / energy", baseSpend: BASE.utilities, baseShare: 0.25, coopShare: 0.65, lever: "energy" },
    { key: "food", label: "Food at home", baseSpend: BASE.foodHome, baseShare: 0.15, coopShare: 0.50, lever: "food" },
    { key: "transport", label: "Transport (vehicle + fuel)", baseSpend: BASE.vehiclePurchase + BASE.otherVehicle + BASE.gasoline, baseShare: 0.15, coopShare: 0.45, lever: "transport" },
    { key: "householdOps", label: "Household operations / care", baseSpend: BASE.householdOps, baseShare: 0.50, coopShare: 0.75, lever: "care" },
    { key: "furnishings", label: "Furnishings / durables", baseSpend: BASE.furnishings, baseShare: 0.10, coopShare: 0.60, lever: "durables" },
    { key: "communications", label: "Communications (internet, phone, cloud)", baseSpend: BASE.communications, baseShare: 0.10, coopShare: 0.70, lever: "comms" },
    { key: "other", label: "Other spending (unmodeled)", baseSpend: null, baseShare: 0.35, coopShare: 0.35, lever: null }
  ];

  function clamp(v, lo, hi) {
    if (lo === undefined) lo = 0;
    if (hi === undefined) hi = 100;
    return Math.max(lo, Math.min(hi, v));
  }

  function defaultState() {
    return {
      year: 2045,
      trust: 55,
      gov: 15,
      active: "diffusion",
      trustFeedback: 0,
      subShare: 0,
      subMonthly: 111,
      coopShare: 0,
      coopPrice: 70,
      mutualAid: 0,
      midYear: 2038,
      speed: 6,
      timeShare: 0,
      timeHours: 8,
      timeValue: 15,
      timeRedeem: 60,
      foodGuarantee: 0,
      housingGuarantee: 0,
      foodLocalization: 0,
      weighting: "equal",
      weights: Object.assign({}, WEIGHT_PRESETS.equal.weights),
      targets: { housing: 20, transport: 25, food: 20, energy: 25, rooftop: 10, ev: 15, comms: 20, durables: 20, care: 15, finance: 30, worker: 10 }
    };
  }

  function progress(st, year, trust) {
    const t = trust != null ? trust : st.trust;
    const mid = st.midYear - (t - 50) * 0.12;
    const scale = Math.max(1.5, st.speed - (t - 50) * 0.02);
    const raw = y => 1 / (1 + Math.exp(-(y - mid) / scale));
    const p = (raw(year) - raw(2026)) / (raw(2050) - raw(2026));
    return Math.max(0, Math.min(1, p));
  }

  function trustAt(st, year) {
    const base = st.trust;
    const fb = clamp(st.trustFeedback || 0, 0, 100) / 100;
    if (fb <= 0) return base;
    // Endogenous trust: successful participation builds trust, which in turn
    // shifts the adoption curve earlier. Solve the fixed point for the year.
    let t = base;
    for (let i = 0; i < 30; i++) {
      const p = progress(st, year, t);
      const next = Math.min(100, base + fb * (100 - base) * p);
      if (Math.abs(next - t) < 0.01) return next;
      t = next;
    }
    return t;
  }

  function compute(st, yearOverride) {
    const yr = yearOverride != null ? yearOverride : st.year;
    const trustEffective = trustAt(st, yr);
    const p = progress(st, yr, trustEffective);
    const eff = {};
    LEVERS.forEach(l => { eff[l.key] = (st.targets[l.key] || 0) / 100 * p; });
    const foodGuarantee = clamp(st.foodGuarantee || 0, 0, 100);
    const housingGuarantee = clamp(st.housingGuarantee || 0, 0, 100);
    const foodLocalization = clamp(st.foodLocalization || 0, 0, 100);

    const maBase = st.mutualAid / 100;
    const maSpill = Math.min(1 - maBase, 0.25 * eff.food);
    const maEffective = Math.min(1, maBase + maSpill);

    const g = {};
    g.housing = eff.housing * BASE.shelter * 0.25;
    g.transport = eff.transport * (BASE.vehiclePurchase + BASE.otherVehicle + BASE.gasoline) * 0.35;
    g.food = eff.food * BASE.foodHome * 0.12;
    g.energy = eff.energy * BASE.utilities * 0.15;
    g.comms = eff.comms * BASE.communications * 0.30;
    g.durables = eff.durables * BASE.furnishings * 0.20;
    g.care = eff.care * BASE.householdOps * 0.30;
    g.finance = eff.finance * 0.5 * 6678 * 0.08;
    g.worker = eff.worker * 0.75 * BASE.income * 0.05;

    const rooftopSave = eff.rooftop * BASE.utilities * 0.25;
    const evSave = eff.ev * (1 - 0.5 * eff.transport) * (BASE.gasoline * 0.60 + BASE.otherVehicle * 0.20);
    const cleanGross = rooftopSave + evSave;

    const coopGross = Object.values(g).reduce((a, b) => a + b, 0);
    const govCost = coopGross * st.gov / 100;
    const subAddressed = st.subMonthly * 12 * st.subShare / 100;
    const coopSpend = subAddressed * st.coopShare / 100 * st.coopPrice / 100;
    const subGross = subAddressed - coopSpend;
    const communityRetained = coopSpend * 0.8;
    const net = coopGross - govCost + subGross + cleanGross;
    const factor = 1 - st.gov / 100;
    const coopSpendGross = g.housing + g.transport + g.food + g.energy + g.comms + g.durables + g.care + g.finance;
    const spendNet = coopSpendGross * factor + subGross + cleanGross;
    const incomeNet = g.worker * factor;
    const commsSaving = g.comms * factor;
    const commsSpend = BASE.communications - commsSaving;

    const localSaving = {
      housing: g.housing * factor,
      utilities: g.energy * factor + rooftopSave,
      food: g.food * factor,
      transport: g.transport * factor + evSave,
      householdOps: g.care * factor,
      furnishings: g.durables * factor,
      communications: g.comms * factor,
      other: 0
    };
    const localEff = {
      housing: eff.housing,
      utilities: clamp(eff.energy + 0.5 * eff.rooftop),
      food: eff.food,
      transport: eff.transport,
      householdOps: eff.care,
      furnishings: eff.durables,
      communications: eff.comms,
      other: 0
    };
    const modeledBase = LOCAL_SECTORS.filter(s => s.baseSpend != null).reduce((a, s) => a + s.baseSpend, 0);
    const fl = foodLocalization / 100;
    const foodEffective = 1 - (1 - eff.food) * (1 - fl);
    const foodCeiling = 0.50 + (0.80 - 0.50) * fl;
    const foodLocalShare = clamp(0.15 + (foodCeiling - 0.15) * foodEffective, 0, 1);
    const localBreakdown = LOCAL_SECTORS.map(s => {
      const baseSpend = s.baseSpend != null ? s.baseSpend : BASE.total - modeledBase;
      let share;
      if (s.key === "food") share = foodLocalShare;
      else share = s.lever ? clamp(s.baseShare + (s.coopShare - s.baseShare) * localEff[s.key], 0, 1) : s.baseShare;
      const spend = Math.max(0, baseSpend - localSaving[s.key]);
      const local = spend * share;
      return {
        key: s.key, label: s.label, baseSpend, spend,
        baseShare: s.baseShare, share,
        baseLocal: baseSpend * s.baseShare, local,
        leak: spend - local
      };
    });
    const localSpendBaseline = localBreakdown.reduce((a, b) => a + b.baseLocal, 0);
    const localSpend = localBreakdown.reduce((a, b) => a + b.local, 0);
    const totalSpendLocal = localBreakdown.reduce((a, b) => a + b.spend, 0);
    const localShareBaseline = BASE.total > 0 ? localSpendBaseline / BASE.total : 0;
    const localShare = totalSpendLocal > 0 ? localSpend / totalSpendLocal : 0;
    const corporateSpend = totalSpendLocal - localSpend;
    const localDelta = localSpend - localSpendBaseline;

    const housingBurdenBase = (BASE.shelter + BASE.utilities) / BASE.afterTax * 100;
    const housingBurden = (BASE.shelter + BASE.utilities - (g.housing + g.energy) * factor - rooftopSave) / BASE.afterTax * 100;
    const housingCostGain = clamp((housingBurdenBase - housingBurden) / housingBurdenBase * 100);
    const tenureGain = clamp(0.85 * eff.housing * 100);
    const volatilityGain = clamp(0.60 * eff.housing * 100);
    const housingStabilityBase = clamp(0.5 * housingCostGain + 0.3 * tenureGain + 0.2 * volatilityGain);
    const housingStability = clamp(housingStabilityBase + housingGuarantee);

    const savingRate = BASE.savingRate + net / BASE.afterTax * 100;
    const debt = BASE.creditCardDebt * Math.exp(-net / 7000);
    const hardship = BASE.hardship * Math.exp(-0.8 * net / 6000);
    const foodInsecurity = BASE.foodInsecurity * Math.exp(-0.15 * eff.food - 0.25 * maEffective - FOOD_GUARANTEE_LOG_EFFECT * foodGuarantee / 100);
    const laborShare = BASE.laborShare + 10 * eff.worker;
    const measuredSpend = BASE.total - spendNet;

    const timeHoursYear = st.timeShare / 100 * st.timeHours * 52;
    const timeCreditValue = timeHoursYear * st.timeValue * st.timeRedeem / 100;
    const timeActivity = clamp(st.timeShare * Math.min(1, st.timeHours / 10) * (st.timeRedeem / 100));

    const trustGain = clamp((trustEffective - 30) / 70);
    // Community connection intensity is derived from existing participation
    // levers, not a new slider: mutual aid 30%, time bank 20%, food co-op 15%,
    // care co-op 15%, housing co-op 10%, trust 10%.
    const communityConnection = clamp(
      0.30 * maEffective +
      0.20 * (timeActivity / 100) +
      0.15 * eff.food +
      0.15 * eff.care +
      0.10 * eff.housing +
      0.10 * trustGain
    );
    const communityBreakdown = COMMUNITY_BASKET.map(item => ({
      key: item.key,
      label: item.label,
      note: item.note,
      fullValue: item.value,
      value: item.value * communityConnection
    }));
    const communityDividend = communityBreakdown.reduce((a, b) => a + b.value, 0);
    const extendedBreakdown = EXTENDED_COMMUNITY_BASKET.map(item => ({
      key: item.key,
      label: item.label,
      note: item.note,
      fullValue: item.value,
      value: item.value * communityConnection
    }));
    const communityExtended = extendedBreakdown.reduce((a, b) => a + b.value, 0);
    const communityTotal = communityDividend + communityExtended;
    const totalCashEquivalent = net + communityTotal;
    const wellbeingEquivalent = communityConnection * WELLBY.lifeSatisfactionGain * WELLBY.valuePerWellby;
    const highEndBreakdown = HIGH_END_BASKET.map(item => ({
      key: item.key,
      label: item.label,
      note: item.note,
      fullValue: item.value,
      value: item.value * communityConnection
    }));
    const highEndValue = highEndBreakdown.reduce((a, b) => a + b.value, 0);
    const highEndMultiplier = communityTotal > 0 ? highEndValue / communityTotal : 0;

    const cleanPower = clamp((eff.energy + eff.rooftop) / 1.5 * 100);
    const evAdoption = clamp(eff.ev * 100);
    const comps = [
      { key: "food", label: "Food security", value: clamp((BASE.foodInsecurity - foodInsecurity) / BASE.foodInsecurity * 100) },
      { key: "housing", label: "Housing stability", value: clamp(housingStability) },
      { key: "finance", label: "Financial resilience", value: clamp((BASE.hardship - hardship) / BASE.hardship * 100) },
      { key: "saving", label: "Savings buffer", value: clamp((savingRate - BASE.savingRate) / 10 * 100) },
      { key: "community", label: "Mutual aid reach", value: clamp(maEffective * 100) },
      { key: "trust", label: "Trust index gain", value: clamp((trustEffective - 30) / 70 * 100) },
      { key: "time", label: "Time-bank activity", value: clamp(timeActivity) },
      { key: "clean", label: "Clean energy (solar/wind)", value: clamp(cleanPower) },
      { key: "ev", label: "EV adoption", value: clamp(evAdoption) }
    ];
    const weights = st.weights || WEIGHT_PRESETS.equal.weights;
    const wOf = c => weights[c.key] != null ? weights[c.key] : 1;
    const wsum = comps.reduce((a, c) => a + wOf(c), 0);
    const wellbeing = {
      score: wsum > 0 ? comps.reduce((a, c) => a + c.value * wOf(c), 0) / wsum : 0,
      components: comps
    };

    return {
      year: yr, progress: p, trustEffective, eff, g,
      coopGross, cleanGross, rooftopSave, evSave,
      subAddressed, coopSpend, subGross, communityRetained,
      govCost, net, spendNet, incomeNet,
      savingRate, debt, hardship, housingBurdenBase, housingBurden,
      housingCostGain, tenureGain, volatilityGain, housingStabilityBase, housingStability,
      foodGuarantee, housingGuarantee,
      gasSpend: BASE.gasoline * (1 - 0.40 * eff.transport),
      grocerySpend: BASE.foodHome * (1 - 0.12 * eff.food),
      commsSaving, commsSpend,
      localBreakdown, localSpendBaseline, localSpend, localShareBaseline, localShare, corporateSpend, localDelta,
      foodLocalization, foodLocalShare,
      maBase, maSpill, maEffective, foodInsecurity, laborShare, measuredSpend,
      timeHoursYear, timeCreditValue,
      communityConnection, communityBreakdown, communityDividend,
      extendedBreakdown, communityExtended, communityTotal,
      totalCashEquivalent, wellbeingEquivalent,
      highEndBreakdown, highEndValue, highEndMultiplier,
      wellbeing
    };
  }

  const api = { VERSION, BASE, LEVERS, WEIGHT_META, WEIGHT_PRESETS, PRESETS, COMMUNITY_BASKET, EXTENDED_COMMUNITY_BASKET, HIGH_END_BASKET, LOCAL_SECTORS, WELLBY, clamp, defaultState, progress, trustAt, compute };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.TransitionModel = api;
})(typeof window !== "undefined" ? window : globalThis);
