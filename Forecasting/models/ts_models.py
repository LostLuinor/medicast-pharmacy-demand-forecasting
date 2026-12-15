"""Classic and deep time-series models on the same 6 backtest windows.

    python models/ts_models.py <group>      group: stats | arima | neural | tft | chronos

stats = AutoETS, AutoTheta, CrostonSBA, TSB, ADIDA, IMAPA; arima = AutoARIMA (statsforecast);
neural = N-HiTS, TiDE; tft = Temporal Fusion Transformer (neuralforecast); chronos = Chronos-Bolt base/small,
used zero-shot. Writes outputs/backtest/<model>.parquet per model (test window only). neural, tft and chronos
need a GPU and were run on Kaggle. Missing packages are installed with pip on first run.
"""
import glob, os, subprocess, sys, time
import numpy as np, pandas as pd

GROUP = sys.argv[1]
PKG = {"stats": ["statsforecast"], "arima": ["statsforecast"], "neural": ["neuralforecast"], "tft": ["neuralforecast"],
       "chronos": ["chronos-forecasting"]}[GROUP]
try:
    __import__(PKG[0].replace("-forecasting", "").replace("-", "_"))
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + PKG, check=True)
here = os.path.dirname(os.path.abspath(__file__))
ON_KAGGLE = os.path.isdir("/kaggle/input")
if ON_KAGGLE:
    os.environ["FORECAST_DATA_DIR"] = os.path.dirname(glob.glob("/kaggle/input/**/splits.json", recursive=True)[0])
sys.path[:0] = [here, os.path.dirname(here)]
from forecast import data, features as F
from forecast import config as C

H = C.HORIZON
p = data.load_panel()
S_ = len(p.series)
uid = (p.series.store_id.astype(str) + "|" + p.series.drug_id.astype(str)).to_numpy()
key = pd.MultiIndex.from_frame(p.series[["store_id", "drug_id"]].astype(str))

# history with stock-out days filled (the 0 is not demand): same weekday a week earlier, repeated
fill = np.where(p.exists & ~p.cens, p.y, np.nan).astype(np.float32)
for _ in range(8):
    prev = np.concatenate([np.full((S_, 7), np.nan, np.float32), fill[:, :-7]], 1)
    gap = np.isnan(fill) & p.exists
    fill[gap] = prev[gap]
fill = np.where(p.exists, np.nan_to_num(fill, nan=0.0), np.nan)       # still unknown -> 0; before launch -> NaN

def long_hist(o, L, pad=False):
    t0 = max(o - L + 1, 0)
    a = fill[:, t0:o + 1]
    if pad: a = np.nan_to_num(a, nan=0.0)          # before launch nothing was sold
    df = pd.DataFrame({"unique_id": np.repeat(uid, a.shape[1]), "ds": np.tile(p.days[t0:o + 1], S_), "y": a.ravel()})
    return df.dropna(subset=["y"]), t0

def futr(o):
    t = np.arange(o + 1, o + 1 + H)
    return pd.DataFrame({"unique_id": np.repeat(uid, H), "ds": np.tile(p.days[t], S_),
                         "promo": p.promo[:, t].ravel().astype(np.float32), "holiday": p.holiday[:, t].ravel().astype(np.float32)})

def to_matrix(fc, col):
    """long forecast (unique_id, ds, col) -> (S, H)"""
    fc = fc.reset_index() if "unique_id" not in fc.columns else fc
    m = fc.pivot(index="unique_id", columns="ds", values=col).reindex(uid)
    return np.maximum(np.nan_to_num(m.to_numpy(np.float32)), 0)

def run_window(o):
    out = {}
    if GROUP in ("stats", "arima"):
        from statsforecast import StatsForecast
        if GROUP == "stats":
            from statsforecast.models import AutoETS, AutoTheta, CrostonSBA, TSB, ADIDA, IMAPA
            models = [AutoETS(season_length=7), AutoTheta(season_length=7), CrostonSBA(), TSB(alpha_d=0.2, alpha_p=0.2),
                      ADIDA(), IMAPA()]
        else:
            from statsforecast.models import AutoARIMA
            models = [AutoARIMA(season_length=7)]
        df, _ = long_hist(o, 364)
        from statsforecast.models import SeasonalNaive
        sf = StatsForecast(models=models, freq="D", n_jobs=4, fallback_model=SeasonalNaive(season_length=7))
        fc = sf.forecast(df=df, h=H)
        for c in [c for c in (fc.columns if "unique_id" in fc.columns else fc.reset_index().columns) if c not in ("unique_id", "ds")]:
            out[c] = to_matrix(fc, c)
    elif GROUP in ("neural", "tft"):
        from neuralforecast import NeuralForecast
        from neuralforecast.losses.pytorch import MAE
        df, _ = long_hist(o, 364, pad=True)
        t0 = max(o - 363, 0); t = np.arange(t0, o + 1)
        ex = pd.DataFrame({"unique_id": np.repeat(uid, len(t)), "ds": np.tile(p.days[t], S_),
                           "promo": p.promo[:, t].ravel().astype(np.float32), "holiday": p.holiday[:, t].ravel().astype(np.float32)})
        df = df.merge(ex, on=["unique_id", "ds"], how="left")
        common = dict(h=H, input_size=112, loss=MAE(), futr_exog_list=["promo", "holiday"], scaler_type="robust", start_padding_enabled=True,
                      max_steps=2000, early_stop_patience_steps=5, val_check_steps=100, random_seed=42, devices=1)
        if GROUP == "neural":
            from neuralforecast.models import NHITS, TiDE
            models = [NHITS(windows_batch_size=1024, **common), TiDE(windows_batch_size=1024, **common)]
        else:
            from neuralforecast.models import TFT
            models = [TFT(hidden_size=64, windows_batch_size=512, **common)]
        nf = NeuralForecast(models=models, freq="D")
        nf.fit(df=df, val_size=H)
        fc = nf.predict(futr_df=futr(o))
        fc = fc.reset_index() if "unique_id" not in fc.columns else fc
        for c in [c for c in fc.columns if c not in ("unique_id", "ds")]:
            out[c] = to_matrix(fc, c)
    elif GROUP == "chronos":
        import torch
        from chronos import BaseChronosPipeline
        for name in ("amazon/chronos-bolt-base", "amazon/chronos-bolt-small"):
            pipe = BaseChronosPipeline.from_pretrained(name, device_map="cuda", torch_dtype=torch.float32)
            ctx = torch.tensor(fill[:, max(o - 511, 0):o + 1], dtype=torch.float32)
            res = []
            for i in range(0, S_, 512):
                q, _ = pipe.predict_quantiles(ctx[i:i + 512], prediction_length=H, quantile_levels=[0.5])
                res.append(q[..., 0].float().cpu().numpy())
            out[name.split("/")[1]] = np.maximum(np.concatenate(res), 0)
    return out

frames = []
for w in data.load_splits()["backtest"]:
    t = time.time(); o = p.day(w["origin"])
    preds = run_window(o)
    df = F.build(p, o)[["store_id", "drug_id", "sale_date", "h", "y", "target_censored"]].copy()
    si = key.get_indexer(pd.MultiIndex.from_frame(df[["store_id", "drug_id"]].astype(str)))
    for name, m in preds.items():
        df[name] = m[si, df.h.to_numpy() - 1]
    df["origin"] = w["origin"]; frames.append(df)
    s = df[df.y.notna()]
    msg = " ".join(f"{n} {np.abs(s[n] - s.y).sum() / s.y.sum():.4f}" for n in preds)
    print(f"{GROUP} {w['origin']} {msg} mins {(time.time() - t) / 60:.1f}", flush=True)
    dest = "/kaggle/working" if ON_KAGGLE else os.path.join(os.path.dirname(here), "outputs", "backtest")
    os.makedirs(dest, exist_ok=True)
    all_ = pd.concat(frames, ignore_index=True)
    for name in preds:
        all_[["store_id", "drug_id", "origin", "sale_date", "y", "target_censored", name]].assign(part="test").rename(
            columns={name: "forecast"}).to_parquet(f"{dest}/{name.lower().replace('-', '_')}.parquet", index=False)
