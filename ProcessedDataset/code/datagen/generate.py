"""Generate the daily Track D dataset (about 4.2M rows) from the Kaggle calibration.

Pipeline per scenario:
  dimensions -> weekly expected demand -> daily split (day-of-week, holidays, promos,
  launch ramps, kickoff events) -> latent daily demand -> daily inventory simulation
  -> observed sales table.

Randomness is split into named, independent streams so the 'normal' and 'kickoff'
scenarios draw identical noise and differ only where the kickoff events act.
"""
from __future__ import annotations

import json
import logging
import warnings

import numpy as np
import pandas as pd
from scipy.stats import poisson

from . import catalog as K
from . import config as C
from .calibrate import load_raw
from .inventory import InventoryInputs, simulate

log = logging.getLogger(__name__)

STREAMS = ["stores", "drugs", "assort", "ar", "wgamma", "dgamma", "du", "split", "extra_u",
           "promo", "price", "short", "delay", "kickoff", "closure", "init", "review"]
CHRONIC = {"Antidiabetic", "Antihypertensive", "Lipid-lowering", "Cardiovascular", "Antiepileptic",
           "Thyroid", "Psychiatric", "Antitubercular", "Immunomodulator", "Urological", "Antigout"}


def rngs(seed: int) -> dict[str, np.random.Generator]:
    children = np.random.SeedSequence(seed).spawn(len(STREAMS))
    return {name: np.random.default_rng(s) for name, s in zip(STREAMS, children)}


# ------------------------------------------------------------------ dimensions
def build_stores(raw_stores: pd.DataFrame, cal: dict, R) -> pd.DataFrame:
    rs = R["stores"]
    eff_by_store = pd.DataFrame({d: v["store_effect"] for d, v in cal["drugs"].items()}).mean(axis=1)
    rows = []
    for _, r in raw_stores.iterrows():
        rows.append(dict(store_id=r.store_id, city=r.city, state=r.state, region=r.region,
                         store_type=K.KAGGLE_STORE_TYPE[r.store_id],
                         catchment_population=int(r.catchment_population),
                         lead_time_days=int(r.supplier_lead_time_weeks * 7 - rs.integers(0, 3)),
                         source="kaggle", _eff=float(eff_by_store[r.store_id])))
    sc = cal["stores"]
    n = len(rows)
    for region, lst in K.NEW_STORES.items():
        for city, state, stype in lst:
            n += 1
            pop = float(np.exp(rs.normal(sc["log_pop_mean"], sc["log_pop_sd"])))
            pop = int(round(np.clip(pop, sc["pop_min"], sc["pop_max"]) / 1000) * 1000)
            lo, hi = K.LEAD_DAYS[stype]
            rows.append(dict(store_id=f"S{n:02d}", city=city, state=state, region=region, store_type=stype,
                             catchment_population=pop, lead_time_days=int(rs.integers(lo, hi + 1)),
                             source="synthetic", _eff=float(rs.normal(0, max(sc["store_effect_sd"], 0.05)))))
    df = pd.DataFrame(rows)
    assert len(df) == C.N_STORES, len(df)
    return df


def build_drugs(cal: dict, R) -> tuple[pd.DataFrame, list[dict]]:
    rd = R["drugs"]
    cd = cal["drugs"]
    pooled_beta = {}
    for d in C.DISEASES:
        vals = [v["beta"][d] for v in cd.values() if d in v["beta"]]
        pooled_beta[d] = float(np.mean(vals)) if vals else 0.5
    rows, params = [], []
    for i, (did, v) in enumerate(cd.items(), start=1):
        rows.append(dict(drug_id=f"D{i:03d}", name=v["name"], category=v["category"], launch_date=pd.NaT,
                         shelf_life_weeks=v["shelf_life_weeks"], unit_price_inr=v["unit_price_inr"],
                         responds_to=";".join(v["responds_to"]) or "none", source="kaggle"))
        params.append(dict(kaggle_id=did, template=did, regime="regular", intercept=v["intercept"],
                           trend=v["trend"], sin=v["season_sin"], cos=v["season_cos"], beta=dict(v["beta"]),
                           lag=v["lag_weeks"], festival=v["festival"], rainfall=v["rainfall"],
                           bias=v["resid_sd"] ** 2 / 2, r_weekly=v["r_weekly"] * 1.5,
                           r_daily=5.0 * float(np.exp(rd.normal(0, 0.2)))))
    launch_iter = iter(K.LAUNCH_DATES)
    for name, cat, tmpl, regime, override in K.NEW_DRUGS:
        i += 1
        t = cd[tmpl]
        amp = float(np.exp(rd.normal(0, 0.3)))
        ph = rd.normal(0, 2.0) * 2 * np.pi / 52
        s, c = t["season_sin"], t["season_cos"]
        sin = amp * (s * np.cos(ph) - c * np.sin(ph))
        cos = amp * (s * np.sin(ph) + c * np.cos(ph))
        dis = t["responds_to"] if override is None else override
        beta = {d: (t["beta"][d] if d in t["beta"] else pooled_beta[d]) * float(np.exp(rd.normal(0, 0.25)))
                for d in dis}
        if regime == "intermittent":
            daily_per_50k = rd.uniform(0.08, 1.2)
            intercept = float(np.log(7 * daily_per_50k)) - 0.09
            r_daily, r_weekly = 0.8, 1e6
        else:
            intercept = t["intercept"] + float(np.clip(rd.normal(-0.4, 0.7), -2.5, 1.0))
            r_daily = (3.0 if regime == "launch" else 5.0) * float(np.exp(rd.normal(0, 0.2)))
            r_weekly = t["r_weekly"] * 1.5
        launch = pd.Timestamp(next(launch_iter)) if regime == "launch" else pd.NaT
        price = float(np.clip(round(t["unit_price_inr"] * np.exp(rd.normal(0, 0.5)), 0), 8, 2500))
        rows.append(dict(drug_id=f"D{i:03d}", name=name, category=cat, launch_date=launch,
                         shelf_life_weeks=t["shelf_life_weeks"], unit_price_inr=price,
                         responds_to=";".join(dis) or "none", source="synthetic"))
        params.append(dict(kaggle_id=None, template=tmpl, regime=regime, intercept=intercept,
                           trend=t["trend"] + rd.normal(0, 0.02), sin=sin, cos=cos, beta=beta, lag=t["lag_weeks"],
                           festival=t["festival"] * float(np.exp(rd.normal(0, 0.25))),
                           rainfall=t["rainfall"] * float(np.exp(rd.normal(0, 0.25))),
                           bias=t["resid_sd"] ** 2 / 2, r_weekly=r_weekly, r_daily=r_daily))
    df = pd.DataFrame(rows)
    assert len(df) == C.N_DRUGS, len(df)
    # Established drugs: date first listed in the chain's catalogue, before the data starts.
    # Own RNG so adding this never shifts any other random draw (sales and sealed hash unchanged).
    rl = np.random.default_rng([C.SEED, 7])
    lo, hi = pd.Timestamp(C.ESTABLISHED_LAUNCH_RANGE[0]), pd.Timestamp(C.ESTABLISHED_LAUNCH_RANGE[1])
    est = df["launch_date"].isna()
    df.loc[est, "launch_date"] = lo + pd.to_timedelta(rl.integers(0, (hi - lo).days + 1, int(est.sum())), unit="D")
    df["launch_date"] = pd.to_datetime(df["launch_date"])
    return df, params


def holiday_table() -> pd.DataFrame:
    regions = list(K.NEW_STORES)
    rows = []
    for d, name, regs in K.HOLIDAYS:
        for r in (regions if regs is None else regs):
            rows.append(dict(holiday_date=pd.Timestamp(d), region=r, name=name, is_national=regs is None))
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ main
def generate(scenario: str = "kickoff") -> dict:
    if scenario not in ("kickoff", "normal"):
        raise ValueError(f"unknown scenario {scenario!r}")
    R = rngs(C.SEED)
    cal = json.loads(C.CALIBRATION.read_text())
    disp, _, raw_stores, ctx = load_raw()

    stores = build_stores(raw_stores, cal, R)
    drugs, params = build_drugs(cal, R)
    S, D = len(stores), len(drugs)
    N = S * D
    dates = pd.date_range(C.START, C.END, freq="D")
    T = len(dates)
    W = T // 7
    day_week = np.arange(T) // 7
    dow = dates.dayofweek.to_numpy()
    kw0 = (C.START - C.KAGGLE_WEEK0).days // 7          # 52
    test_t0 = (C.TEST_START - C.START).days             # first sealed day index
    test_kw = np.arange(kw0 + test_t0 // 7, kw0 + W)    # kaggle weeks in the test window

    s_idx = np.repeat(np.arange(S), D)                  # series -> store
    d_idx = np.tile(np.arange(D), S)                    # series -> drug
    regions = sorted(ctx["region"].unique())
    reg_of_store = stores["region"].map({r: i for i, r in enumerate(regions)}).to_numpy()
    stype = stores["store_type"].to_numpy()

    # ---- context tensor (region, kaggle_week) with optional kickoff flu wave
    ctx = ctx.sort_values(["region", "week"])
    KW = ctx["week"].max() + 1
    def ctx_mat(col):
        return ctx.pivot(index="region", columns="week", values=col).loc[regions].to_numpy()
    sev = {d: ctx_mat(f"sev_{d}") for d in C.DISEASES}
    fest, rain = ctx_mat("festival_intensity"), ctx_mat("rainfall_anomaly")
    woy = ctx.groupby("week")["week_of_year"].first().to_numpy()
    spike_regions = np.array([regions.index(r) for r in C.KICKOFF_SPIKE_REGIONS])
    wave_profile = np.array([0.35, 0.75, 1.0, 0.85])[: len(test_kw)]
    sev_bump = np.zeros((len(regions), KW))
    if scenario == "kickoff":
        sev_bump[np.ix_(spike_regions, test_kw)] = C.KICKOFF_SPIKE_SEV_BUMP * wave_profile
    # Baseline demand never sees the bump: kickoff effects act only through test-window multipliers
    # below, so everything before the sealed window is identical across scenarios. The published
    # illness table does carry the bump.
    sev_pub = dict(sev)
    sev_pub[C.KICKOFF_SPIKE_DISEASE] = sev[C.KICKOFF_SPIKE_DISEASE] + sev_bump

    # ---- weekly expected demand for every series (W weeks)
    kws = kw0 + np.arange(W)
    t_years = kws / 52.0
    ang = 2 * np.pi * woy[kws] / 52.0
    logmu = np.zeros((N, W))
    pop_term = np.log(stores["catchment_population"].to_numpy() / 5e4) + stores["_eff"].to_numpy()
    for j, p in enumerate(params):
        rows = np.arange(j, N, D)                        # this drug at every store
        reg = reg_of_store
        lm = (p["intercept"] + p["bias"] + p["trend"] * t_years + p["sin"] * np.sin(ang) + p["cos"] * np.cos(ang))
        lm = np.broadcast_to(lm, (S, W)).copy()
        for dis, b in p["beta"].items():
            lm += b * sev[dis][reg][:, kws - p["lag"]]
        lm += p["festival"] * fest[reg][:, kws] + p["rainfall"] * rain[reg][:, kws]
        logmu[rows] = lm + pop_term[:, None]
    # store x drug affinity and persistent weekly shocks (synthetic series only)
    synthetic = ~((stores["source"].to_numpy()[s_idx] == "kaggle") & (drugs["source"].to_numpy()[d_idx] == "kaggle"))
    affinity = R["assort"].normal(0, C.AFFINITY_SIGMA, N) - C.AFFINITY_SIGMA ** 2 / 2
    ar = np.zeros((N, W))
    eps = R["ar"].normal(0, C.WEEKLY_AR_SIGMA, (N, W))
    for w in range(W):
        ar[:, w] = (C.WEEKLY_AR_RHO * ar[:, w - 1] if w else 0) + eps[:, w]
    r_w = np.array([p["r_weekly"] for p in params])[d_idx]
    wg = R["wgamma"].gamma(np.minimum(r_w, 1e4)[:, None], 1.0 / np.minimum(r_w, 1e4)[:, None], (N, W))
    mu_w = np.exp(logmu + affinity[:, None] + ar - C.WEEKLY_AR_SIGMA ** 2 / (2 * (1 - C.WEEKLY_AR_RHO ** 2))) * wg

    # ---- store-day open flags and within-week day shares
    hol = holiday_table()
    hol_set = {(r, d) for r, d in zip(hol["region"], hol["holiday_date"])}
    is_hol = np.array([[(stores.region[s], d) in hol_set for d in dates] for s in range(S)])
    pre_hol = np.zeros_like(is_hol)
    pre_hol[:, :-1] = is_hol[:, 1:]
    dow_w = np.array([K.DOW[t] for t in stype])[:, dow]                 # (S, T)
    rc = R["closure"]
    closes_on_hol = np.where(stype == "govt_generic", 1.0, np.where(stype == "independent", rc.uniform(0.2, 0.6, S), 0.0))
    hol_closed = is_hol & (rc.random((S, T)) < closes_on_hol[:, None])
    store_open = (dow_w > 0) & ~hol_closed
    wgt = dow_w * np.where(is_hol, K.HOLIDAY_DEMAND_MULT, 1.0) * np.where(pre_hol, K.PRE_HOLIDAY_MULT, 1.0) * store_open
    share = wgt / wgt.reshape(S, W, 7).sum(axis=2).repeat(7, axis=1)  # (S, T)

    # ---- assortment, launch roll-out and active mask
    regime = np.array([p["regime"] for p in params])[d_idx]
    launch = drugs["launch_date"].to_numpy()[d_idx]
    ra = R["assort"]
    p_int = {"chain": 1.0, "hospital": 0.95, "independent": 0.9, "govt_generic": 0.75}
    p_lau = {"chain": 1.0, "hospital": 0.85, "independent": 0.85, "govt_generic": 0.6}
    st = stype[s_idx]
    u = ra.random(N)
    stocked = np.where(regime == "intermittent", u < np.vectorize(p_int.get)(st),
                       np.where(regime == "launch", u < np.vectorize(p_lau.get)(st), True))
    start = np.zeros(N, dtype=np.int64)
    lmask = regime == "launch"
    rollout = np.where(st == "chain", ra.integers(0, 8, N), ra.integers(7, 43, N))
    start[lmask] = ((pd.to_datetime(launch[lmask]) - C.START).days.to_numpy() + rollout[lmask])
    start = np.where(stocked, start, T)
    active = np.arange(T)[None, :] >= start[:, None]
    active &= start[:, None] < T

    # ---- daily expected demand
    lam = mu_w[:, day_week] * share[s_idx]
    tau = ra.uniform(14, 60, N)
    age = np.arange(T)[None, :] - start[:, None]
    ramp = np.where(lmask[:, None], 1 - np.exp(-np.maximum(age + 1, 0) / tau[:, None]), 1.0)
    lam *= ramp

    # promotions: chain stores share a chain-wide calendar per drug; independents have their own
    rp = R["promo"]
    promo = np.zeros((N, T), dtype=bool)
    eligible_drug = np.array([p["regime"] != "intermittent" for p in params])
    def add_events(mask_rows, n_events_rate):
        out = np.zeros((len(mask_rows), T), dtype=bool)
        k = rp.poisson(n_events_rate, len(mask_rows))
        for r_i in range(len(mask_rows)):
            for _ in range(k[r_i]):
                ln = rp.integers(C.PROMO_LEN_DAYS[0], C.PROMO_LEN_DAYS[1] + 1)
                s0 = rp.integers(0, T - ln)
                out[r_i, s0:s0 + ln] = True
        return out
    chain_cal = add_events(np.arange(D), C.PROMO_EVENTS_PER_SERIES)       # (D, T)
    indep_rows = np.flatnonzero((st == "independent") & eligible_drug[d_idx])
    promo[indep_rows] = add_events(indep_rows, C.PROMO_EVENTS_PER_SERIES * 0.8)
    chain_rows = np.flatnonzero((st == "chain") & eligible_drug[d_idx])
    promo[chain_rows] = chain_cal[d_idx[chain_rows]]
    promo &= active
    uplift = np.exp(rp.normal(np.log(C.PROMO_UPLIFT_MEAN), 0.15, N))
    post = np.zeros_like(promo)
    for k in range(1, 8):
        post[:, k:] |= promo[:, :-k]
    post &= ~promo
    mult = np.where(promo, uplift[:, None], np.where(post, C.POST_PROMO_DIP, 1.0))
    discount = rp.uniform(*C.PROMO_DISCOUNT, N)

    # kickoff: category spike + flu response + store closures with rebound
    rk = R["kickoff"]
    closed_kick = np.zeros((S, T), dtype=bool)
    closure_stores = rk.choice(S, C.KICKOFF_N_CLOSED_STORES, replace=False)
    closure_spans = []
    for s in closure_stores:
        ln = rk.integers(C.KICKOFF_CLOSURE_DAYS[0], C.KICKOFF_CLOSURE_DAYS[1] + 1)
        s0 = test_t0 + rk.integers(3, C.HORIZON - ln - 2)
        closure_spans.append((int(s), int(s0), int(ln)))
    if scenario == "kickoff":
        day_bump = sev_bump[:, kw0 + day_week]                          # (regions, T)
        cat = drugs["category"].to_numpy()[d_idx]
        in_cat = cat == C.KICKOFF_SPIKE_CATEGORY
        bump_s = day_bump[reg_of_store][s_idx] / C.KICKOFF_SPIKE_SEV_BUMP   # 0..1 wave profile
        beta_flu = np.array([p["beta"].get(C.KICKOFF_SPIKE_DISEASE, 0.0) for p in params])[d_idx]
        flu_mult = np.exp(beta_flu[:, None] * bump_s * C.KICKOFF_SPIKE_SEV_BUMP)
        mult *= np.where(in_cat[:, None], 1 + (C.KICKOFF_SPIKE_PEAK_MULT - 1) * bump_s, flu_mult)
        chronic = np.isin(cat, list(CHRONIC))
        for s, s0, ln in closure_spans:
            closed_kick[s, s0:s0 + ln] = True
            rows = np.flatnonzero((s_idx == s) & chronic)
            mult[np.ix_(rows, np.arange(s0 + ln, min(s0 + ln + 2, T)))] *= C.KICKOFF_REBOUND
    lam_final = lam * mult

    # ---- latent demand draws
    is_anchor = ~synthetic
    r_d = np.array([p["r_daily"] for p in params])[d_idx]
    G = R["dgamma"].gamma(r_d[:, None], 1.0 / r_d[:, None], (N, T))
    U = R["du"].random((N, T))
    demand = np.zeros((N, T), dtype=np.int64)
    syn = np.flatnonzero(synthetic)
    m = lam_final[syn] * G[syn]
    demand[syn] = np.where(m > 0, poisson.ppf(U[syn], np.maximum(m, 1e-12)), 0).astype(np.int64)

    # anchors: split Kaggle weekly demand over days, then add promo/kickoff extra on top
    anc = np.flatnonzero(is_anchor)
    kd = disp.assign(sid=disp.store_id.str[1:].astype(int) - 1, did=disp.drug_id.str[1:].astype(int) - 1)
    kd = kd[(kd.week >= kw0) & (kd.week < kw0 + W)]
    weekly = np.zeros((N, W))
    weekly[kd.sid.to_numpy() * D + kd.did.to_numpy(), kd.week.to_numpy() - kw0] = kd.demand.to_numpy()
    sh = share[s_idx[anc]].reshape(len(anc), W, 7)
    n = weekly[anc].astype(np.int64)
    split = R["split"].multinomial(n.reshape(-1), sh.reshape(-1, 7)).reshape(len(anc), T)
    base = weekly[anc][:, day_week] * share[s_idx[anc]]
    extra_lam = np.maximum(mult[anc] - 1, 0) * base
    deficit = np.minimum(mult[anc], 1.0)            # post-promo dip thins demand
    U2 = R["extra_u"].random((len(anc), T))
    thin = R["extra_u"].random((len(anc), T))
    extra = np.where(extra_lam > 0, poisson.ppf(U2, np.maximum(extra_lam, 1e-12)), 0).astype(np.int64)
    kept = np.where(deficit < 1, (split * deficit + thin).astype(np.int64), split)
    demand[anc] = kept + extra
    lam_final[anc] = base * mult[anc]

    open_mat = (store_open & ~closed_kick)[s_idx]
    demand = np.where(active & store_open[s_idx], demand, 0)   # kickoff-closed days keep (lost) latent demand

    # ---- inventory simulation
    rs_ = R["short"]
    fill = np.ones((N, T))
    shortage_log = []
    reg_names = np.array(regions)
    cand = np.flatnonzero(np.array([p["regime"] == "regular" for p in params]))
    for _ in range(C.N_SHORTAGE_EPISODES):
        dj = int(rs_.choice(cand))
        rg = int(rs_.integers(len(regions)))
        ln = int(rs_.integers(C.SHORTAGE_DAYS[0], C.SHORTAGE_DAYS[1] + 1))
        t0 = int(rs_.integers(28, T - ln))
        rows = np.flatnonzero((d_idx == dj) & (reg_of_store[s_idx] == rg))
        fill[rows, t0:t0 + ln] = rs_.uniform(0.0, 0.3)
        shortage_log.append(dict(drug_id=drugs.drug_id[dj], region=reg_names[rg],
                                 start=str(dates[t0].date()), days=ln))
    rdl = R["delay"]
    late = rdl.random((N, T)) < C.SUPPLIER_DELAY_PROB
    delay = np.where(late, rdl.integers(C.SUPPLIER_DELAY_DAYS[0], C.SUPPLIER_DELAY_DAYS[1] + 1, (N, T)), 0)

    steady = np.where(active, lam, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        plan = np.nanmean(np.where(np.arange(T)[None, :] < start[:, None] + 56, steady, np.nan), axis=1)
    plan = np.nan_to_num(plan, nan=0.0)
    ri = R["init"]
    plan = np.where(lmask, plan / np.maximum(ramp[:, -1], 0.3) * ri.uniform(0.4, 1.6, N), plan)
    pack = np.where(plan > 20, 10, np.where(plan > 3, 5, 1))
    review_store = R["review"].integers(0, 6, S)               # Mon..Sat (govt stores are shut Sundays)
    inp = InventoryInputs(
        demand=demand, is_open=open_mat, active=active, start=start,
        lead=stores["lead_time_days"].to_numpy()[s_idx], review_dow=review_store[s_idx], dow=dow,
        z=np.vectorize(C.SERVICE_Z.get)(st).astype(float), plan_mean=plan, pack=pack,
        min_stock=np.where(regime == "intermittent", 2, pack), fill=fill, delay=delay,
        init_cover=np.where(lmask, 7.0, ri.uniform(10, 21, N)) + 0.0,
    )
    sold, closing = simulate(inp)

    # ---- prices
    rpr = R["price"]
    type_factor = {"chain": 1.0, "independent": 1.0, "hospital": 0.92, "govt_generic": 0.45}
    store_f = np.vectorize(type_factor.get)(stype) * np.exp(rpr.normal(0, 0.02, S))
    revision = 1 + rpr.uniform(0, 0.04, D)
    after_rev = dates >= pd.Timestamp("2025-04-01")
    base_price = drugs["unit_price_inr"].to_numpy()[d_idx] * store_f[s_idx]
    price = base_price[:, None] * np.where(after_rev[None, :], revision[d_idx][:, None], 1.0)
    price = np.round(np.where(promo, price * (1 - discount[:, None]), price), 2)

    # ---- assemble long tables (active cells only)
    ii, tt = np.nonzero(active)
    sales = pd.DataFrame({
        "store_id": stores["store_id"].to_numpy()[s_idx[ii]],
        "drug_id": drugs["drug_id"].to_numpy()[d_idx[ii]],
        "sale_date": dates[tt],
        "units_sold": sold[ii, tt],
        "closing_stock": closing[ii, tt],
        "unit_price": price[ii, tt],
        "promo_flag": promo[ii, tt],
        "is_open": open_mat[ii, tt],
    })
    truth = pd.DataFrame({
        "store_id": sales.store_id, "drug_id": sales.drug_id, "sale_date": sales.sale_date,
        "latent_demand": demand[ii, tt].astype(np.int32),
        "expected_demand": np.round(lam_final[ii, tt], 3),
        "kickoff_closed": closed_kick[s_idx[ii], tt],
        "supply_fill": np.round(fill[ii, tt], 2),
    })
    illness = (pd.DataFrame([(regions[r], C.KAGGLE_WEEK0 + pd.Timedelta(weeks=int(w)), d, float(sev_pub[d][r, w]))
                             for d in C.DISEASES for r in range(len(regions)) for w in range(kw0 - 12, KW)],
                            columns=["region", "week_start", "disease", "severity"]).round({"severity": 3}))
    meta = dict(scenario=scenario, seed=C.SEED, rows=len(sales), series=int(active.any(axis=1).sum()),
                closures=[dict(store_id=stores.store_id[s], start=str(dates[s0].date()), days=ln)
                          for s, s0, ln in closure_spans] if scenario == "kickoff" else [],
                spike=dict(category=C.KICKOFF_SPIKE_CATEGORY, disease=C.KICKOFF_SPIKE_DISEASE,
                           regions=C.KICKOFF_SPIKE_REGIONS) if scenario == "kickoff" else None,
                shortages=shortage_log)
    return dict(stores=stores.drop(columns="_eff"), drugs=drugs, sales=sales, truth=truth,
                illness=illness, holidays=hol, params=params, meta=meta)


def write(out: dict) -> None:
    scen = out["meta"]["scenario"]
    od = C.scenario_dir(scen)
    td = C.TRUTH if scen == "kickoff" else C.TRUTH / f"scenario_{scen}"
    od.mkdir(parents=True, exist_ok=True)
    td.mkdir(parents=True, exist_ok=True)
    for name in ("stores", "drugs", "illness", "holidays"):
        out[name].to_parquet(od / f"{name}.parquet", index=False)
    out["sales"].to_parquet(od / "sales.parquet", index=False)
    out["truth"].to_parquet(td / "latent_demand.parquet", index=False)
    (td / "drug_params.json").write_text(json.dumps(
        [dict(drug_id=did, **{k: v for k, v in p.items()}) for did, p in zip(out["drugs"].drug_id, out["params"])],
        indent=1, default=float))
    # meta names the kickoff closures/spike inside the sealed window, so it lives with the sealed data
    C.SEALED.mkdir(parents=True, exist_ok=True)
    tag = "" if scen == "kickoff" else f"_{scen}"
    (C.SEALED / f"generation_meta{tag}.json").write_text(json.dumps(out["meta"], indent=2))
    log.info("[%s] wrote %d sales rows (%d series) to %s", scen, out["meta"]["rows"], out["meta"]["series"], od)
