"""Level 2 model variants, each run on the same 6 backtest windows as forecast/evaluate.py.

    python models/backtest_models.py <variant>

Writes outputs/backtest/<variant>.parquet (store_id, drug_id, origin, sale_date, part, y, target_censored, forecast):
part="test" is the 28-day window being scored, part="val" the 28 days before it (used to fit the 80% range).
The neural / sequence variants need a GPU; they were run on Kaggle (the script finds the data under
/kaggle/input there and writes to /kaggle/working). Variants are listed in VARIANTS at the bottom.
"""
import glob, json, os, sys, time
import numpy as np, pandas as pd

VARIANT = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
ON_KAGGLE = os.path.isdir("/kaggle/input")
if ON_KAGGLE:
    os.environ["FORECAST_DATA_DIR"] = os.path.dirname(glob.glob("/kaggle/input/**/splits.json", recursive=True)[0])
    os.environ["FORECAST_OUT_DIR"] = "/kaggle/working/out"
sys.path[:0] = [here, os.path.dirname(here)]
from forecast import data, features as F, models as M
from forecast import config as C

def keep_rows(df, with_stockouts):
    k = df.y.notna()
    return k if with_stockouts else k & ~df.target_censored

def lgb_variant(params, with_stockouts):
    def run(p, o):
        P = dict(M.LGB_PARAMS); P.pop("tweedie_variance_power", None); P.update(params)
        if "tweedie_variance_power" in params or params.get("objective") == "tweedie":
            P["tweedie_variance_power"] = 1.3
        M.LGB_PARAMS = P
        M._xy = lambda df, feats: (df.loc[keep_rows(df, with_stockouts), feats], df.loc[keep_rows(df, with_stockouts), "y"])
        model, feats, val = M.train_lgbm(p, o)
        te = F.build(p, o)
        te["pred"] = M.predict_lgbm(model, feats, te)
        val["pred"] = val["lgbm"]
        return te, val, model.best_iteration
    return run

def cat_variant(with_stockouts):
    def run(p, o):
        from catboost import CatBoostRegressor
        tr_o, val_o = M.training_origins(p, o)
        tr, val, te = F.build_many(p, tr_o), F.build(p, val_o), F.build(p, o)
        feats = F.feature_columns(tr)
        cats = [c for c in feats if str(tr[c].dtype) == "category"]
        def X(df):
            x = df[feats].copy()
            for c in cats: x[c] = x[c].astype(str)
            return x
        kt, kv = keep_rows(tr, with_stockouts), keep_rows(val, with_stockouts)
        common = dict(iterations=4000, learning_rate=0.08, depth=8, loss_function="Quantile:alpha=0.5",
                      od_type="Iter", od_wait=150, random_seed=42, verbose=500)
        try:
            m = CatBoostRegressor(task_type="GPU", **common)
            m.fit(X(tr[kt]), tr.y[kt], cat_features=cats, eval_set=(X(val[kv]), val.y[kv]))
        except Exception as e:
            print("GPU failed, CPU instead:", e, flush=True)
            m = CatBoostRegressor(thread_count=4, **common)
            m.fit(X(tr[kt]), tr.y[kt], cat_features=cats, eval_set=(X(val[kv]), val.y[kv]))
        te["pred"] = np.maximum(m.predict(X(te)), 0)
        val["pred"] = np.maximum(m.predict(X(val)), 0)
        return te, val, m.get_best_iteration()
    return run


def _tables(p, o, step=None):
    if step:
        first = p.day(M.FIRST_TRAIN_ORIGIN); val_o = o - C.HORIZON
        tr_o = list(range(val_o - C.HORIZON, first - 1, -step))[::-1]
    else:
        tr_o, val_o = M.training_origins(p, o)
    return F.build_many(p, tr_o), F.build(p, val_o), F.build(p, o)

def lgb_dense_variant():
    def run(p, o):
        import lightgbm as lgb
        tr, val, te = _tables(p, o, step=7)
        feats = F.feature_columns(tr)
        P = dict(M.LGB_PARAMS); P.pop("tweedie_variance_power", None); P.update(objective="l1", learning_rate=0.03)
        kt, kv = tr.y.notna(), val.y.notna()
        m = lgb.train(P, lgb.Dataset(tr.loc[kt, feats], tr.y[kt]), 6000,
                      valid_sets=[lgb.Dataset(val.loc[kv, feats], val.y[kv])],
                      callbacks=[lgb.early_stopping(150, verbose=False)])
        te["pred"] = np.maximum(m.predict(te[feats], num_iteration=m.best_iteration), 0)
        val["pred"] = np.maximum(m.predict(val[feats], num_iteration=m.best_iteration), 0)
        return te, val, m.best_iteration
    return run

def xgb_variant():
    def run(p, o):
        import xgboost as xgb
        tr, val, te = _tables(p, o)
        feats = F.feature_columns(tr)
        kt, kv = tr.y.notna(), val.y.notna()
        dt = xgb.DMatrix(tr.loc[kt, feats], tr.y[kt], enable_categorical=True)
        dv = xgb.DMatrix(val.loc[kv, feats], val.y[kv], enable_categorical=True)
        prm = dict(objective="reg:absoluteerror", eta=0.05, max_depth=9, min_child_weight=50, subsample=0.8,
                   colsample_bytree=0.8, tree_method="hist", device="cuda", max_cat_to_onehot=1, seed=42)
        try:
            m = xgb.train(prm, dt, 5000, evals=[(dv, "val")], early_stopping_rounds=150, verbose_eval=500)
        except Exception as e:
            print("GPU failed, CPU instead:", e, flush=True)
            prm.update(device="cpu", nthread=4)
            m = xgb.train(prm, dt, 5000, evals=[(dv, "val")], early_stopping_rounds=150, verbose_eval=500)
        rng = (0, m.best_iteration + 1)
        te["pred"] = np.maximum(m.predict(xgb.DMatrix(te[feats], enable_categorical=True), iteration_range=rng), 0)
        val["pred"] = np.maximum(m.predict(xgb.DMatrix(val[feats], enable_categorical=True), iteration_range=rng), 0)
        return te, val, m.best_iteration
    return run

def nn_variant(seed=42):
    """Neural net: embeddings for store, drug and the categorical clues + the numeric clues.
    Output = series level x positive multiplier; trained on absolute error (median) of actual sales."""
    def run(p, o):
        import torch, torch.nn as nn
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        torch.manual_seed(seed); np.random.seed(seed)
        tr, val, te = _tables(p, o)
        feats = F.feature_columns(tr)
        cats = ["store_id", "drug_id"] + [c for c in feats if str(tr[c].dtype) == "category"]
        nums = [c for c in feats if c not in cats]
        vocab = {c: {v: i + 1 for i, v in enumerate(sorted(pd.concat([tr[c], val[c], te[c]]).astype(str).unique()))} for c in cats}
        def level(df):
            l = df["mean_28"].to_numpy(np.float32)
            for alt in ("mean_91", "drug_level_scaled_to_store", "drug_mean_28_all_stores"):
                if alt in df: l = np.where(np.isnan(l), df[alt].to_numpy(np.float32), l)
            return np.nan_to_num(l, nan=1.0) + 0.1
        def numx(df):
            x = df[nums].to_numpy(np.float32)
            return np.sign(x) * np.log1p(np.abs(x))
        xt = numx(tr); mu = np.nanmean(xt, 0); sd = np.nanstd(xt, 0) + 1e-3
        def tens(df):
            x = (numx(df) - mu) / sd
            x = np.concatenate([np.nan_to_num(x), np.isnan(x).astype(np.float32)], 1)
            c = np.stack([df[k].astype(str).map(vocab[k]).fillna(0).to_numpy(np.int64) for k in cats], 1)
            return torch.tensor(x), torch.tensor(c), torch.tensor(level(df)), torch.tensor(df.y.fillna(-1).to_numpy(np.float32))
        class Net(nn.Module):
            def __init__(s, nx):
                super().__init__()
                s.emb = nn.ModuleList([nn.Embedding(len(vocab[k]) + 1, min(32, len(vocab[k]) // 2 + 2)) for k in cats])
                d = nx + sum(e.embedding_dim for e in s.emb)
                s.mlp = nn.Sequential(nn.Linear(d, 512), nn.SiLU(), nn.Dropout(0.1), nn.Linear(512, 256), nn.SiLU(),
                                      nn.Dropout(0.1), nn.Linear(256, 128), nn.SiLU(), nn.Linear(128, 1))
            def forward(s, x, c, l):
                z = torch.cat([x] + [e(c[:, i]) for i, e in enumerate(s.emb)], 1)
                return l * nn.functional.softplus(s.mlp(z).squeeze(1))
        T, V, E = tens(tr), tens(val), tens(te)
        net = Net(T[0].shape[1]).to(dev)
        opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=1e-5)
        def predict(D):
            net.eval(); out = []
            with torch.no_grad():
                for i in range(0, len(D[0]), 65536):
                    out.append(net(*(t[i:i + 65536].to(dev) for t in D[:3])).cpu())
            net.train(); return torch.cat(out).numpy()
        keep = T[3] >= 0; T = tuple(t[keep] for t in T)
        best, best_state, bad, n = 9e9, None, 0, len(T[0])
        for ep in range(40):
            perm = torch.randperm(n)
            for g in opt.param_groups: g["lr"] = 2e-3 * (0.85 ** ep)
            for i in range(0, n, 4096):
                b = perm[i:i + 4096]; x, c, l, y = (t[b].to(dev) for t in T)
                loss = (net(x, c, l) - y).abs().mean()
                opt.zero_grad(); loss.backward(); opt.step()
            pv = predict(V); yv = V[3].numpy(); m = yv >= 0
            w = np.abs(pv[m] - yv[m]).sum() / yv[m].sum()
            print(f"  epoch {ep} val WAPE {w:.4f}", flush=True)
            if w < best - 1e-4: best, bad, best_state = w, 0, {k: v.clone() for k, v in net.state_dict().items()}
            else:
                bad += 1
                if bad >= 4: break
        net.load_state_dict(best_state)
        te["pred"] = predict(E); val["pred"] = predict(V)
        return te, val, ep
    return run

def seq_variant(arch="gru", seed=42, L=112):
    """Sequence model: reads the last L days of raw daily sales (plus stock-out, open, promo, price, holiday and
    illness signals) and outputs all 28 days at once, using the known future calendar / promo / price / holiday.
    Output = series level x positive multiplier, trained on absolute error of actual sales (median)."""
    def run(p, o):
        import torch, torch.nn as nn
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        torch.manual_seed(seed); np.random.seed(seed)
        S_, T_ = p.y.shape; H = C.HORIZON
        y = np.where(p.exists, np.nan_to_num(p.y), 0).astype(np.float32)
        dem = np.where(p.exists & ~p.cens, p.y, np.nan).astype(np.float32)
        with np.errstate(all="ignore"):
            pr = p.price / np.nanmean(np.where(p.price > 0, p.price, np.nan), 1, keepdims=True)
        pr = np.nan_to_num(pr, nan=1.0).astype(np.float32)
        wk = np.searchsorted(p.illness_weeks.values, (p.days - pd.Timedelta(days=C.ILLNESS_LAG_DAYS)).values, "right") - 1
        ill = np.where(wk[None, :] >= 0, p.illness[:, np.clip(wk, 0, None)], 0).astype(np.float32)
        ill = np.nan_to_num(ill / (np.nanstd(ill) + 1e-6))
        dow = p.days.dayofweek.values
        doy = p.days.dayofyear.values
        cal = np.stack([np.sin(2*np.pi*dow/7), np.cos(2*np.pi*dow/7), np.sin(2*np.pi*doy/365.25), np.cos(2*np.pi*doy/365.25)], 1).astype(np.float32)
        hol = p.holiday[:, :T_].astype(np.float32)
        enc = np.stack([y, p.cens.astype(np.float32), p.open_.astype(np.float32), p.exists.astype(np.float32),
                        p.promo.astype(np.float32), pr, hol, ill], 2)                                    # (S,T,8)
        known = np.concatenate([np.broadcast_to(cal[None], (S_, T_, 4)), np.stack([p.promo.astype(np.float32), pr, hol], 2)], 2)  # (S,T,7)
        tgt = np.where(p.exists, p.y, np.nan).astype(np.float32)
        G = lambda a: torch.tensor(np.ascontiguousarray(a)).to(dev)
        ENC, KN, DEM, TGT = G(enc), G(known), G(dem), G(tgt)
        codes = {k: torch.tensor(pd.factorize(p.series[k].astype(str))[0]).to(dev) for k in ["store_id", "drug_id", "category"]}
        nlev = {k: int(v.max()) + 1 for k, v in codes.items()}

        def batch(s, oo):
            t = oo[:, None] - L + 1 + torch.arange(L, device=dev)[None]
            x = ENC[s[:, None], t]                                                   # (B,L,8)
            d = DEM[s[:, None], t]
            lvl = torch.nan_to_num(torch.nanmean(d, 1), nan=0.0) + 0.5
            x = torch.cat([x[..., :1] / lvl[:, None, None], x[..., 1:]], 2)
            tf = oo[:, None] + 1 + torch.arange(H, device=dev)[None]
            k = KN[s[:, None], tf]                                                    # (B,H,7)
            return x, k, lvl, TGT[s[:, None], tf]

        class Net(nn.Module):
            def __init__(s_):
                super().__init__()
                hd = 128
                s_.inp = nn.Linear(enc.shape[2], hd)
                if arch == "gru":
                    s_.rnn = nn.GRU(hd, hd, 2, batch_first=True, dropout=0.1)
                else:
                    s_.pos = nn.Parameter(torch.randn(L, hd) * 0.02)
                    s_.tf = nn.TransformerEncoder(nn.TransformerEncoderLayer(hd, 4, 256, 0.1, batch_first=True), 3)
                s_.es = nn.Embedding(nlev["store_id"], 16); s_.ed = nn.Embedding(nlev["drug_id"], 32)
                s_.ec = nn.Embedding(nlev["category"], 8); s_.eh = nn.Embedding(H, 8)
                d = 2 * hd + 16 + 32 + 8 + 8 + known.shape[2] + 1
                s_.dec = nn.Sequential(nn.Linear(d, 256), nn.SiLU(), nn.Dropout(0.1), nn.Linear(256, 128), nn.SiLU(), nn.Linear(128, 1))
            def forward(s_, x, k, lvl, sidx):
                z = s_.inp(x)
                if arch == "gru":
                    out, hN = s_.rnn(z); ctx = torch.cat([hN[-1], out.mean(1)], 1)
                else:
                    out = s_.tf(z + s_.pos); ctx = torch.cat([out[:, -1], out.mean(1)], 1)
                B = x.shape[0]
                st = torch.cat([ctx, s_.es(codes["store_id"][sidx]), s_.ed(codes["drug_id"][sidx]), s_.ec(codes["category"][sidx]),
                                torch.log1p(lvl)[:, None]], 1)
                st = st[:, None].expand(B, H, st.shape[1])
                hh = s_.eh(torch.arange(H, device=x.device))[None].expand(B, H, 8)
                return lvl[:, None] * nn.functional.softplus(s_.dec(torch.cat([st, hh, k], 2)).squeeze(2))

        first = max(p.day(M.FIRST_TRAIN_ORIGIN), L - 1)
        val_o = o - H
        tr_os = torch.arange(first, val_o - H + 1, device=dev)          # every day is an origin: targets end <= val_o
        net = Net().to(dev)
        opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-5)
        allS = torch.arange(S_, device=dev)

        def predict(oo):
            net.eval(); out = []
            with torch.no_grad():
                for i in range(0, S_, 2048):
                    s = allS[i:i + 2048]; x, k, lvl, _ = batch(s, torch.full_like(s, oo))
                    out.append(net(x, k, lvl, s))
            net.train(); return torch.cat(out).cpu().numpy()          # (S,H)

        def wape_at(oo):
            pv = predict(oo); yt = tgt[:, oo + 1: oo + 1 + H]; m = ~np.isnan(yt)
            return np.abs(pv[m] - yt[m]).sum() / yt[m].sum(), pv

        best, bad, state = 9e9, 0, None
        for ep in range(60):
            for g in opt.param_groups: g["lr"] = 1e-3 * (0.93 ** ep)
            for _ in range(150):
                s = torch.randint(0, S_, (1024,), device=dev)
                oo = tr_os[torch.randint(0, len(tr_os), (1024,), device=dev)]
                x, k, lvl, yt = batch(s, oo)
                m = ~torch.isnan(yt)
                loss = ((net(x, k, lvl, s) - torch.nan_to_num(yt)).abs() * m).sum() / m.sum().clamp(min=1)
                opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(net.parameters(), 1.0); opt.step()
            w, _ = wape_at(val_o)
            print(f"  epoch {ep} val WAPE {w:.4f}", flush=True)
            if w < best - 1e-4: best, bad, state = w, 0, {kk: v.clone() for kk, v in net.state_dict().items()}
            else:
                bad += 1
                if bad >= 6: break
        net.load_state_dict(state)
        key = pd.MultiIndex.from_frame(p.series[["store_id", "drug_id"]].astype(str))
        res = []
        for oo in (o, val_o):
            df = F.build(p, oo)
            pv = predict(oo)
            si = key.get_indexer(pd.MultiIndex.from_frame(df[["store_id", "drug_id"]].astype(str)))
            df["pred"] = pv[si, df.h.to_numpy() - 1]
            res.append(df)
        return res[0], res[1], ep
    return run

def nn2_variant(seeds=(1, 2, 3, 4, 5), step=7, raw=28, width=1024, patience=6):
    """Neural net v2: the clues + the raw last `raw` days of sales and stock-out flags (scaled by the series level),
    store/drug/category embeddings, a wider net, origins every `step` days, and an average of several seeds."""
    def run(p, o):
        import torch, torch.nn as nn
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        tr, val, te = _tables(p, o, step=step)
        feats = F.feature_columns(tr)
        cats = ["store_id", "drug_id"] + [c for c in feats if str(tr[c].dtype) == "category"]
        nums = [c for c in feats if c not in cats]
        vocab = {c: {v: i + 1 for i, v in enumerate(sorted(pd.concat([tr[c], val[c], te[c]]).astype(str).unique()))} for c in cats}
        key = pd.MultiIndex.from_frame(p.series[["store_id", "drug_id"]].astype(str))
        yy = np.where(p.exists, np.nan_to_num(p.y), np.nan).astype(np.float32)
        cc = p.cens.astype(np.float32)
        def level(df):
            l = df["mean_28"].to_numpy(np.float32)
            for alt in ("mean_91", "drug_level_scaled_to_store", "drug_mean_28_all_stores"):
                if alt in df: l = np.where(np.isnan(l), df[alt].to_numpy(np.float32), l)
            return np.nan_to_num(l, nan=1.0) + 0.1
        def numx(df):
            x = df[nums].to_numpy(np.float32)
            return np.sign(x) * np.log1p(np.abs(x))
        xt = numx(tr); mu = np.nanmean(xt, 0); sd = np.nanstd(xt, 0) + 1e-3; del xt
        def tens_part(df):
            x = (numx(df) - mu) / sd
            x = np.concatenate([np.nan_to_num(x), np.isnan(x).astype(np.float32)], 1)
            si = key.get_indexer(pd.MultiIndex.from_frame(df[["store_id", "drug_id"]].astype(str)))
            oi = p.days.get_indexer(pd.to_datetime(df["origin"]))
            t = oi[:, None] - raw + 1 + np.arange(raw)[None]
            lv = level(df)
            r = yy[si[:, None], t] / lv[:, None]
            r = np.concatenate([np.nan_to_num(np.log1p(np.clip(r, 0, 50))), np.isnan(r).astype(np.float32), cc[si[:, None], t]], 1)
            x = np.concatenate([x, r], 1).astype(np.float16)
            c = np.stack([df[k].astype(str).map(vocab[k]).fillna(0).to_numpy(np.int32) for k in cats], 1)
            return x, c, lv, df.y.fillna(-1).to_numpy(np.float32)
        def tens(df, only_known=False):
            if only_known: df = df[df.y.notna()]
            parts = [tens_part(df.iloc[i:i + 400_000]) for i in range(0, len(df), 400_000)]
            out = tuple(torch.from_numpy(np.concatenate([q[j] for q in parts])) for j in range(4))
            del parts; return out
        T = tens(tr, only_known=True); del tr
        import gc; gc.collect()
        V, E = tens(val), tens(te)
        class Net(nn.Module):
            def __init__(s_, nx):
                super().__init__()
                s_.emb = nn.ModuleList([nn.Embedding(len(vocab[k]) + 1, min(32, len(vocab[k]) // 2 + 2)) for k in cats])
                d = nx + sum(e.embedding_dim for e in s_.emb)
                s_.mlp = nn.Sequential(nn.Linear(d, width), nn.SiLU(), nn.Dropout(0.15), nn.Linear(width, width // 2), nn.SiLU(),
                                       nn.Dropout(0.1), nn.Linear(width // 2, 256), nn.SiLU(), nn.Linear(256, 1))
            def forward(s_, x, c, l):
                z = torch.cat([x] + [e(c[:, i]) for i, e in enumerate(s_.emb)], 1)
                return l * nn.functional.softplus(s_.mlp(z).squeeze(1))
        def predict(net, D):
            net.eval(); out = []
            with torch.no_grad():
                for i in range(0, len(D[0]), 65536):
                    x, c, l = (t[i:i + 65536].to(dev) for t in D[:3]); out.append(net(x.float(), c.long(), l).cpu())
            net.train(); return torch.cat(out).numpy()
        yv = V[3].numpy(); mv = yv >= 0
        pv_all, pe_all, n = [], [], len(T[0])
        for sd_ in seeds:
            torch.manual_seed(sd_); np.random.seed(sd_)
            net = Net(T[0].shape[1]).to(dev)
            opt = torch.optim.AdamW(net.parameters(), lr=1.5e-3, weight_decay=1e-5)
            best, bad, state = 9e9, 0, None
            for ep in range(40):
                for g in opt.param_groups: g["lr"] = 1.5e-3 * (0.9 ** ep)
                perm = torch.randperm(n)
                for i in range(0, n, 8192):
                    b = perm[i:i + 8192]; x, c, l, y = (t[b].to(dev, non_blocking=True) for t in T)
                    loss = (net(x.float(), c.long(), l) - y).abs().mean()
                    opt.zero_grad(); loss.backward(); opt.step()
                pv = predict(net, V); w = np.abs(pv[mv] - yv[mv]).sum() / yv[mv].sum()
                print(f"  seed {sd_} epoch {ep} val WAPE {w:.4f}", flush=True)
                if w < best - 1e-4: best, bad, state = w, 0, {k: v.clone() for k, v in net.state_dict().items()}
                else:
                    bad += 1
                    if bad >= patience: break
            net.load_state_dict(state)
            pv_all.append(predict(net, V)); pe_all.append(predict(net, E))
            pv = np.mean(pv_all, 0)
            print(f"  ensemble of {len(pv_all)}: val WAPE {np.abs(pv[mv] - yv[mv]).sum() / yv[mv].sum():.4f}", flush=True)
        te["pred"] = np.mean(pe_all, 0); val["pred"] = np.mean(pv_all, 0)
        return te, val, len(seeds)
    return run

VARIANTS = {
    "nn2_raw_ens": nn2_variant(),
    "nn2_raw56_ens": nn2_variant(seeds=(6, 7, 8, 9, 10), raw=56),
    "seq_gru": seq_variant("gru"),
    "seq_transformer": seq_variant("transformer"),
    "lgb_l1_sales_small": lgb_variant({"objective": "l1", "num_leaves": 63, "min_data_in_leaf": 500, "feature_fraction": 0.6, "learning_rate": 0.03}, True),
    "nn_median_sales": nn_variant(),
    "nn_median_sales_s2": nn_variant(7),
    "xgb_median_sales": xgb_variant(),
    "lgb_l1_sales_dense": lgb_dense_variant(),
    "lgb_l1_demand": lgb_variant({"objective": "l1"}, False),
    "lgb_l1_sales": lgb_variant({"objective": "l1"}, True),
    "lgb_tweedie_sales": lgb_variant({"objective": "tweedie"}, True),
    "cat_median_sales": cat_variant(True),
}

p = data.load_panel()
out = []
for w in data.load_splits()["backtest"]:
    t = time.time(); o = p.day(w["origin"])
    te, val, it = VARIANTS[VARIANT](p, o)
    cols = ["store_id", "drug_id", "sale_date", "y", "target_censored", "pred"]
    te = te[cols].assign(origin=w["origin"], part="test"); val = val[cols].assign(origin=w["origin"], part="val")
    out += [te, val]
    s = te[te.y.notna()]
    print(f"{VARIANT} {w['origin']} WAPE {np.abs(s.pred - s.y).sum() / s.y.sum():.4f} iters {it} "
          f"mins {(time.time() - t) / 60:.1f}", flush=True)
    dest = "/kaggle/working" if ON_KAGGLE else os.path.join(os.path.dirname(here), "outputs", "backtest")
    os.makedirs(dest, exist_ok=True)
    pd.concat(out, ignore_index=True).rename(columns={"pred": "forecast"}).to_parquet(f"{dest}/{VARIANT}.parquet", index=False)
