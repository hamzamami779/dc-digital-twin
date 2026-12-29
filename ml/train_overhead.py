"""
Step 2 - Predict the non-IT power (overhead) of the ESIF data center.

    python ml/train_overhead.py               # reads TimescaleDB, writes predictions back
    python ml/train_overhead.py --source parquet --no-db   # offline, from data/ files

Models compared on a chronological test period (default: last 12 months):
  1. Persistence      - overhead = value 24 h earlier (strong, simple baseline)
  2. Twin             - value 24 h earlier + ML correction from what changed since
                        (IT load, temperature, wet-bulb, humidity). Only uses
                        information >= 24 h old plus today's IT load and weather.
  3. Cooling model    - ML model of the cooling-tower power alone from IT load and
                        weather: the physical part used for "what if" questions.

Outputs: results/metrics.json, results/*.png, and table ml_overhead_pred in the DB.
"""
import argparse
import io
import json
import os
import contextlib

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

import data as D

ROOT = D.ROOT
RESULTS = os.path.join(ROOT, "results")
LAG = 96  # 24 h of 15-minute steps

TWIN_FEATURES = ["d_it_24h", "d_temp_24h", "d_wb_24h", "d_rh_24h", "it_power_kw", "temp_c",
                 "wetbulb_c", "rh_pct", "temp_mean_24h", "it_change_1h", "ref_vs_7d",
                 "hour_sin", "hour_cos", "doy_sin", "doy_cos", "weekday"]
COOLING_FEATURES = D.FEATURES


def gbm():
    return HistGradientBoostingRegressor(max_iter=600, learning_rate=0.05, max_leaf_nodes=31,
                                         l2_regularization=1.0, min_samples_leaf=100,
                                         random_state=0)


def add_twin_features(df):
    oh = df["overhead_kw"]
    df["oh_ref"] = oh.shift(LAG)
    for col, short in [("it_power_kw", "it"), ("temp_c", "temp"), ("wetbulb_c", "wb"), ("rh_pct", "rh")]:
        df[f"d_{short}_24h"] = df[col] - df[col].shift(LAG)
    df["ref_vs_7d"] = df["oh_ref"] - oh.rolling("7D", min_periods=200).mean().shift(LAG)
    df["target_delta"] = oh - df["oh_ref"]
    return df


def scores(y, pred, it):
    pue_t, pue_p = (it + y) / it, (it + pred) / it
    return {"mae_kw": round(mean_absolute_error(y, pred), 2),
            "rmse_kw": round(mean_squared_error(y, pred) ** 0.5, 2),
            "r2": round(r2_score(y, pred), 3),
            "pue_mae": round(mean_absolute_error(pue_t, pue_p), 4),
            "pue_within_0_01_pct": round(100 * float((abs(pue_t - pue_p) <= 0.01).mean()), 1)}


def plots(test, pred_twin, cool_model, train, metrics):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(RESULTS, exist_ok=True)

    # 1. Actual vs predicted, last 6 weeks of the test period
    w = test.index >= test.index.max() - pd.Timedelta(days=42)
    fig, ax = plt.subplots(figsize=(12, 4))
    ax.plot(test.index[w], test["overhead_kw"][w], lw=0.8, label="Actual", color="black")
    ax.plot(test.index[w], test["oh_ref"][w], lw=0.8, label="Persistence (24 h before)", color="tab:orange", alpha=0.7)
    ax.plot(test.index[w], pred_twin[w], lw=0.8, label="Twin (ML)", color="tab:green")
    ax.set_ylabel("Overhead (kW)"); ax.set_title("ESIF overhead - last 6 weeks of the test period")
    ax.legend(); fig.tight_layout(); fig.savefig(os.path.join(RESULTS, "overhead_actual_vs_pred.png"), dpi=130); plt.close(fig)

    # 2. What-if: cooling power vs wet-bulb temperature at three IT loads
    base = train[COOLING_FEATURES].median()
    wb = np.linspace(-10, 20, 61)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for it in (1500, 2500, 3500):
        X = pd.DataFrame([base] * len(wb))
        X["it_power_kw"] = X["it_mean_24h"] = X["it_mean_7d"] = it
        X["wetbulb_c"] = wb
        X["temp_c"] = X["temp_mean_24h"] = wb + 6  # typical dry-bulb / wet-bulb gap
        ax.plot(wb, cool_model.predict(X[COOLING_FEATURES]), label=f"IT = {it} kW")
    ax.set_xlabel("Outdoor wet-bulb temperature (°C)"); ax.set_ylabel("Predicted cooling-tower power (kW)")
    ax.set_title("What-if: cooling power vs weather (ML cooling model)"); ax.legend(); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(os.path.join(RESULTS, "whatif_cooling_vs_wetbulb.png"), dpi=130); plt.close(fig)

    # 3. Error comparison
    names = ["persistence", "twin"]
    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.bar(["Persistence\n(24 h before)", "Twin (ML)"], [metrics["test"][n]["rmse_kw"] for n in names],
           color=["tab:orange", "tab:green"])
    ax.set_ylabel("RMSE on test period (kW)"); ax.set_title("Overhead prediction error")
    fig.tight_layout(); fig.savefig(os.path.join(RESULTS, "error_comparison.png"), dpi=130); plt.close(fig)


def write_db(all_rows, split_cut):
    import psycopg
    out = all_rows[["overhead_kw", "oh_ref", "twin_kw"]].dropna().copy()
    out["split"] = np.where(out.index >= split_cut, "test", "train")
    with psycopg.connect(D.DSN) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS ml_overhead_pred (
                          bucket TIMESTAMPTZ PRIMARY KEY, actual_kw DOUBLE PRECISION,
                          persistence_kw DOUBLE PRECISION, twin_kw DOUBLE PRECISION, split TEXT)""")
        conn.execute("TRUNCATE ml_overhead_pred")
        with conn.cursor().copy("COPY ml_overhead_pred (bucket, actual_kw, persistence_kw, twin_kw, split) FROM STDIN") as cp:
            for ts, r in out.iterrows():
                cp.write_row((ts, r.overhead_kw, r.oh_ref, r.twin_kw, r.split))
        conn.commit()
    print(f"[ok] {len(out):,} predictions written to table ml_overhead_pred")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["db", "parquet"], default="db")
    ap.add_argument("--test-start", default="2024-09-01", help="first day of the test period")
    ap.add_argument("--no-db", action="store_true", help="do not write predictions to the database")
    args = ap.parse_args()

    print(f"Loading 15-minute data from {args.source} ...")
    with contextlib.redirect_stdout(io.StringIO()):
        df = D.load_15min(args.source)
    df = add_twin_features(D.make_features(df))
    cut = pd.Timestamp(args.test_start, tz="UTC")

    d = df.dropna(subset=TWIN_FEATURES + ["target_delta", "overhead_kw"])
    train, test = d[d.index < cut], d[d.index >= cut]
    print(f"Train: {train.index.min():%Y-%m-%d} -> {train.index.max():%Y-%m-%d} ({len(train):,} rows)")
    print(f"Test : {test.index.min():%Y-%m-%d} -> {test.index.max():%Y-%m-%d} ({len(test):,} rows)")

    twin = gbm().fit(train[TWIN_FEATURES], train["target_delta"])
    pred_twin = test["oh_ref"] + twin.predict(test[TWIN_FEATURES])

    c = df.dropna(subset=COOLING_FEATURES + ["cooling_kw"])
    c_train, c_test = c[c.index < cut], c[c.index >= cut]
    cool = gbm().fit(c_train[COOLING_FEATURES], c_train["cooling_kw"])
    cool_pred = cool.predict(c_test[COOLING_FEATURES])

    it, y = test["it_power_kw"], test["overhead_kw"]
    sample = test.sample(min(5000, len(test)), random_state=0)
    pi = permutation_importance(twin, sample[TWIN_FEATURES], sample["target_delta"], n_repeats=3,
                                random_state=0, scoring="neg_mean_absolute_error")
    metrics = {
        "test_period": [f"{test.index.min():%Y-%m-%d}", f"{test.index.max():%Y-%m-%d}"],
        "test": {"persistence": scores(y, test["oh_ref"], it), "twin": scores(y, pred_twin, it)},
        "cooling_model": {"mae_kw": round(mean_absolute_error(c_test["cooling_kw"], cool_pred), 2),
                          "r2": round(r2_score(c_test["cooling_kw"], cool_pred), 3)},
        "twin_feature_importance_kw": dict(sorted(
            ((f, round(float(v), 2)) for f, v in zip(TWIN_FEATURES, pi.importances_mean)),
            key=lambda kv: -kv[1])),
    }
    os.makedirs(RESULTS, exist_ok=True)
    with open(os.path.join(RESULTS, "metrics.json"), "w") as f:
        json.dump(metrics, f, indent=2)

    print("\n=== Results on the test period ===")
    for name, m in metrics["test"].items():
        print(f"{name:12s} MAE {m['mae_kw']:6.2f} kW  RMSE {m['rmse_kw']:6.2f} kW  R2 {m['r2']:.3f}  "
              f"PUE error {m['pue_mae']:.4f} (within ±0.01: {m['pue_within_0_01_pct']}%)")
    cm = metrics["cooling_model"]
    print(f"cooling model (physics part only): MAE {cm['mae_kw']} kW, R2 {cm['r2']}")
    print("Most useful inputs for the twin:", list(metrics["twin_feature_importance_kw"])[:5])

    plots(test, pred_twin, cool, c_train, metrics)
    print(f"[ok] plots and metrics saved in {RESULTS}")

    if args.source == "db" and not args.no_db:
        allrows = d.copy()
        allrows["twin_kw"] = allrows["oh_ref"] + twin.predict(allrows[TWIN_FEATURES])
        write_db(allrows, cut)


if __name__ == "__main__":
    main()
