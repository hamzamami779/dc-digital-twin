"""
Step 3 - Same approach as ESIF, on a second real site: ORNL Frontier (2023, 10-minute data).

    python ml/frontier.py              # loads the Excel file into the DB, trains, writes predictions
    python ml/frontier.py --no-db      # offline (no database)

Target: facility accessory power (everything that is not compute).
Inputs: compute power, coolant supply temperature (a proxy for outdoor conditions, since the
dataset has no weather) and the calendar; the twin also uses the value 24 h earlier.
Compares with the published benchmark (arXiv 2601.02275).
"""
import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "results", "frontier")
DSN = os.environ.get("DCTWIN_DSN", "postgresql://dctwin:dctwin_local@localhost:5432/dctwin")
XLSX = os.path.join(ROOT, "data", "Frontier HPC & Facility Data.xlsx")
LAG = 144  # 24 h of 10-minute steps
COLS = ["ts", "r1", "f1", "r2", "f2", "r3", "f3", "return_avg_c", "supply_c", "flow_gpm",
        "wh1", "wh2", "wh3", "waste_heat_mw", "it_mw", "acc_mw", "total_mw", "pue"]
TWIN_F = ["d_it_mw", "d_supply_c", "it_mw", "supply_c", "it_change_1h", "ref_vs_7d",
          "hour_sin", "hour_cos", "weekday"]
SURR_F = ["it_mw", "supply_c", "return_avg_c", "flow_gpm", "waste_heat_mw", "hour_sin", "hour_cos", "weekday"]


def gbm():
    return HistGradientBoostingRegressor(max_iter=600, learning_rate=0.05, max_leaf_nodes=31,
                                         l2_regularization=1.0, min_samples_leaf=50, random_state=0)


def load_excel():
    raw = pd.read_excel(XLSX, sheet_name="Frontier2023", header=0, skiprows=[1]).iloc[:, :18]
    raw.columns = COLS
    df = raw.set_index(pd.to_datetime(raw["ts"]).dt.tz_localize("UTC")).drop(columns="ts")
    # recompute the columns stored as Excel formulas, so values never depend on Excel
    df["flow_gpm"] = df[["f1", "f2", "f3"]].sum(axis=1, min_count=3)
    df["total_mw"] = df["it_mw"] + df["acc_mw"]
    df["pue"] = df["total_mw"] / df["it_mw"]
    return df.asfreq("10min")


def features(df):
    df = df.copy()
    df["acc_ref"] = df["acc_mw"].shift(LAG)
    for c in ("it_mw", "supply_c"):
        df[f"d_{c}"] = df[c] - df[c].shift(LAG)
    df["it_change_1h"] = df["it_mw"] - df["it_mw"].shift(6)
    df["ref_vs_7d"] = df["acc_ref"] - df["acc_mw"].rolling("7D", min_periods=300).mean().shift(LAG)
    h = df.index.hour + df.index.minute / 60
    df["hour_sin"], df["hour_cos"] = np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24)
    df["weekday"] = df.index.day_of_week
    df["target"] = df["acc_mw"] - df["acc_ref"]
    return df


def scores(y, p, it):
    pt, pp = (it + y) / it, (it + p) / it
    return {"mae_kw": round(1000 * mean_absolute_error(y, p), 1),
            "rmse_kw": round(1000 * mean_squared_error(y, p) ** 0.5, 1),
            "r2": round(r2_score(y, p), 3),
            "pue_mae": round(mean_absolute_error(pt, pp), 5),
            "pue_within_0_01_pct": round(100 * float((abs(pt - pp) <= 0.01).mean()), 1)}


def to_db(df, pred):
    import psycopg
    cols = ["it_mw", "acc_mw", "total_mw", "pue", "supply_c", "return_avg_c", "flow_gpm", "waste_heat_mw"]
    rows = df[cols].dropna(subset=["it_mw"])
    with psycopg.connect(DSN) as conn:
        conn.execute("TRUNCATE frontier"); conn.execute("TRUNCATE frontier_pred")
        with conn.cursor().copy(f"COPY frontier (ts, {', '.join(cols)}) FROM STDIN") as cp:
            for ts, r in rows.iterrows():
                cp.write_row([ts] + [None if pd.isna(v) else float(v) for v in r])
        with conn.cursor().copy("COPY frontier_pred (ts, actual_mw, persistence_mw, twin_mw, split) FROM STDIN") as cp:
            for ts, r in pred.iterrows():
                cp.write_row((ts, float(r.actual), float(r.persistence), float(r.twin), r.split))
        conn.commit()
    print(f"[ok] {len(rows):,} Frontier rows and {len(pred):,} predictions written to the database")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-start", default="2023-10-01")
    ap.add_argument("--no-db", action="store_true")
    args = ap.parse_args()

    df = features(load_excel())
    print(f"Frontier: {df['it_mw'].notna().sum():,} rows, {df.index.min():%Y-%m-%d} -> {df.index.max():%Y-%m-%d}, "
          f"{df['it_mw'].isna().mean():.1%} missing; mean PUE {df['pue'].mean():.3f}")
    cut = pd.Timestamp(args.test_start, tz="UTC")
    d = df.dropna(subset=TWIN_F + SURR_F + ["target", "acc_mw"])
    tr, te = d[d.index < cut], d[d.index >= cut]
    print(f"Train {len(tr):,} rows (before {cut:%Y-%m-%d}), test {len(te):,} rows")

    twin = gbm().fit(tr[TWIN_F], tr["target"])
    p_twin = te["acc_ref"] + twin.predict(te[TWIN_F])
    surr = gbm().fit(tr[SURR_F], tr["acc_mw"])
    p_surr = surr.predict(te[SURR_F])
    # Same surrogate with a RANDOM split, to show how much it flatters the scores
    rtr, rte = train_test_split(d, test_size=0.2, random_state=0)
    p_rand = gbm().fit(rtr[SURR_F], rtr["acc_mw"]).predict(rte[SURR_F])

    y, it = te["acc_mw"], te["it_mw"]
    m = {"test_period": [f"{te.index.min():%Y-%m-%d}", f"{te.index.max():%Y-%m-%d}"],
         "chronological": {"persistence": scores(y, te["acc_ref"], it), "twin": scores(y, p_twin, it),
                           "surrogate_from_plant_state": scores(y, p_surr, it)},
         "random_split_surrogate": scores(rte["acc_mw"], p_rand, rte["it_mw"]),
         "published_benchmark_arxiv_2601_02275": {"mae_kw": 26.0, "pue_within_0_01_pct": 98.7,
                                                  "split": "not stated"}}
    os.makedirs(RESULTS, exist_ok=True)
    json.dump(m, open(os.path.join(RESULTS, "metrics.json"), "w"), indent=2)

    print("\n=== Frontier, chronological test ===")
    for n, s in m["chronological"].items():
        print(f"{n:28s} MAE {s['mae_kw']:6.1f} kW  R2 {s['r2']:6.3f}  PUE error {s['pue_mae']:.5f} (within ±0.01: {s['pue_within_0_01_pct']}%)")
    s = m["random_split_surrogate"]
    print(f"{'surrogate, RANDOM split':28s} MAE {s['mae_kw']:6.1f} kW  R2 {s['r2']:6.3f}  (within ±0.01: {s['pue_within_0_01_pct']}%)")
    print("published benchmark          MAE   26.0 kW                       (within ±0.01: 98.7%)")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    w = te.index >= te.index.max() - pd.Timedelta(days=21)
    fig, ax = plt.subplots(figsize=(12, 4))
    ax.plot(te.index[w], 1000 * y[w], lw=0.8, color="black", label="Actual")
    ax.plot(te.index[w], 1000 * te["acc_ref"][w], lw=0.8, color="tab:orange", alpha=0.7, label="Persistence (24 h before)")
    ax.plot(te.index[w], 1000 * p_twin[w], lw=0.8, color="tab:green", label="Twin (ML)")
    ax.set_ylabel("Accessory power (kW)"); ax.set_title("Frontier - last 3 weeks of the test period"); ax.legend()
    fig.tight_layout(); fig.savefig(os.path.join(RESULTS, "frontier_actual_vs_pred.png"), dpi=130); plt.close(fig)
    print(f"[ok] metrics and plot saved in {RESULTS}")

    if not args.no_db:
        allp = d.copy()
        allp["twin"] = allp["acc_ref"] + twin.predict(allp[TWIN_F])
        pred = pd.DataFrame({"actual": allp["acc_mw"], "persistence": allp["acc_ref"], "twin": allp["twin"],
                             "split": np.where(allp.index >= cut, "test", "train")})
        to_db(df, pred)


if __name__ == "__main__":
    main()
