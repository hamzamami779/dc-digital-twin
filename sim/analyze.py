"""
Step 4 - Analyse the Paris simulations (sim/grid.py) and load them into TimescaleDB.

    python sim/analyze.py            # plots + summary + DB tables sim_grid, sim_steps
    python sim/analyze.py --no-db

Key idea: the simulated servers draw much more power when warmer (~4 %/°C) than measured
servers (0.35-0.5 %/°C, two Swiss colocation sites, arXiv 2509.26163). So total energy is
recomputed for a range of server sensitivities k, giving the break-even k above which
raising the room setpoint costs more IT energy than it saves in cooling.
"""
import argparse, glob, json, os
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM = os.path.join(ROOT, "results", "sim")
DSN = os.environ.get("DCTWIN_DSN", "postgresql://dctwin:dctwin_local@localhost:5432/dctwin")
H = 1 / 6  # hours per 10-minute step
REAL_K = (0.0035, 0.005)  # measured server power increase per °C of inlet temperature


def load_runs():
    runs = {}
    for f in glob.glob(os.path.join(SIM, "steps", "*.parquet")):
        n = os.path.basename(f)[:-8]
        runs[(float(n.split("_")[0][2:]), float(n.split("chw")[1]))] = pd.read_parquet(f)
    return runs


def totals(runs, k=None, base_key=(20.0, 5.0)):
    """Annual MWh per setpoint pair. k=None: simulator's own IT power; else IT rescaled with k."""
    base = runs[base_key]
    rows = []
    for (sp, chw), df in sorted(runs.items()):
        it = df["it_w"].values if k is None else base["it_w"].values * (1 + k * (df["max_inlet_c"].values - base["max_inlet_c"].values))
        it_mwh, cool_mwh = it.sum() * H / 1e6, df["cooling_w"].sum() * H / 1e6
        rows.append({"setpoint": sp, "chw": chw, "it_mwh": it_mwh, "cooling_mwh": cool_mwh,
                     "total_mwh": it_mwh + cool_mwh, "pue": (it_mwh + cool_mwh) / it_mwh,
                     "mean_inlet_c": float(df["max_inlet_c"].mean()), "max_inlet_c": float(df["max_inlet_c"].max())})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--no-db", action="store_true"); args = ap.parse_args()
    runs = load_runs()
    sim = totals(runs)
    real = totals(runs, k=np.mean(REAL_K))
    lo, hi = runs[(20.0, 5.0)], runs[(30.0, 5.0)]
    d_inlet = float((hi["max_inlet_c"] - lo["max_inlet_c"]).mean())
    cool_saving = (lo["cooling_w"].sum() - hi["cooling_w"].sum()) * H / 1e6
    it_base = lo["it_w"].sum() * H / 1e6
    k_break = cool_saving / (it_base * d_inlet)
    k_sim = (hi["it_w"].sum() / lo["it_w"].sum() - 1) / d_inlet

    best_sim = sim.loc[sim["total_mwh"].idxmin()]; best_real = real.loc[real["total_mwh"].idxmin()]
    ref = real[(real.setpoint == 20) & (real.chw == 5)].iloc[0]
    summary = {
        "weather": "Paris-Orly typical year (TMYx 2011-2025)",
        "simulations": len(runs),
        "server_sensitivity_simulator_per_C": round(float(k_sim), 4),
        "server_sensitivity_measured_per_C": list(REAL_K),
        "break_even_sensitivity_per_C": round(float(k_break), 4),
        "cooling_saving_20_to_30C_mwh": round(float(cool_saving), 1),
        "mean_inlet_rise_20_to_30C": round(d_inlet, 2),
        "best_with_simulator_servers": {k: round(float(best_sim[k]), 3) for k in ("setpoint", "chw", "total_mwh", "pue")},
        "best_with_measured_servers": {k: round(float(best_real[k]), 3) for k in ("setpoint", "chw", "total_mwh", "pue")},
        "measured_servers_saving_vs_20C_pct": round(100 * (1 - best_real.total_mwh / ref.total_mwh), 1),
        "measured_servers_cooling_saving_pct": round(100 * (1 - best_real.cooling_mwh / ref.cooling_mwh), 1),
        "chiller_hours_at_20C": round(float((lo["chiller_electricity_rate"] > 100).sum() * H), 0),
    }
    os.makedirs(SIM, exist_ok=True)
    summary = json.loads(json.dumps(summary, default=float))
    json.dump(summary, open(os.path.join(SIM, "summary.json"), "w"), indent=2)
    sim.assign(servers="simulator").to_csv(os.path.join(SIM, "totals_simulator_servers.csv"), index=False)
    real.assign(servers="measured").to_csv(os.path.join(SIM, "totals_measured_servers.csv"), index=False)
    print(json.dumps(summary, indent=2))

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    # 1. The PUE trap
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    for df, lab, c in [(sim, f"Simulator servers ({100*k_sim:.0f} %/°C of inlet)", "tab:red"), (real, "Measured servers (~0.4 %/°C)", "tab:green")]:
        d = df[df.chw == 5].sort_values("setpoint")
        ax.plot(d["pue"], d["total_mwh"], "o-", color=c, label=lab)
        for _, r in d.iterrows():
            ax.annotate(f"{int(r.setpoint)}°C", (r.pue, r.total_mwh), textcoords="offset points", xytext=(5, 4), fontsize=8)
    ax.set_xlabel("Annual PUE"); ax.set_ylabel("Total annual energy (MWh)")
    ax.set_title("Raising the room setpoint: PUE always improves,\ntotal energy depends on the servers"); ax.legend(); ax.grid(alpha=.3)
    fig.tight_layout(); fig.savefig(os.path.join(SIM, "pue_trap.png"), dpi=130); plt.close(fig)
    # 2. Break-even sensitivity
    ks = np.linspace(0, max(0.03, 1.05 * k_sim), 120)
    saving = [100 * (cool_saving - it_base * k * d_inlet) / (it_base + lo["cooling_w"].sum() * H / 1e6) for k in ks]
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ax.plot(100 * ks, saving, color="black"); ax.axhline(0, color="grey", lw=.8)
    ax.axvspan(100 * REAL_K[0], 100 * REAL_K[1], color="tab:green", alpha=.25, label="Measured servers")
    ax.axvline(100 * k_break, color="tab:orange", ls="--", label=f"Break-even: {100 * k_break:.1f} %/°C")
    ax.axvline(100 * k_sim, color="tab:red", ls=":", label=f"Simulator servers: {100 * k_sim:.1f} %/°C")
    ax.set_xlabel("Server power increase per °C of inlet temperature (%/°C)")
    ax.set_ylabel("Total energy saved, 20 → 30 °C setpoint (%)")
    ax.set_title("Should the room run warmer? (Paris, simulated air-cooled hall)"); ax.legend(); ax.grid(alpha=.3)
    fig.tight_layout(); fig.savefig(os.path.join(SIM, "break_even_sensitivity.png"), dpi=130); plt.close(fig)
    # 3. Monthly cooling energy
    fig, ax = plt.subplots(figsize=(8, 4.2)); w = 0.27
    for i, sp in enumerate([20, 24, 30]):
        mth = runs[(float(sp), 5.0)].groupby("month")["cooling_w"].sum() * H / 1e6
        ax.bar(mth.index + (i - 1) * w, mth.values, w, label=f"Setpoint {sp} °C")
    ax.set_xticks(range(1, 13)); ax.set_xlabel("Month"); ax.set_ylabel("Cooling energy (MWh)")
    ax.set_title("Cooling energy per month, Paris"); ax.legend(); fig.tight_layout()
    fig.savefig(os.path.join(SIM, "monthly_cooling.png"), dpi=130); plt.close(fig)
    print(f"[ok] plots saved in {SIM}")

    if not args.no_db:
        import psycopg
        with psycopg.connect(DSN) as conn:
            conn.execute("TRUNCATE sim_grid"); conn.execute("TRUNCATE sim_steps")
            with conn.cursor().copy("COPY sim_grid (setpoint, chw, servers, it_mwh, cooling_mwh, total_mwh, pue, mean_inlet_c) FROM STDIN") as cp:
                for df, lab in [(sim, "simulator"), (real, "measured")]:
                    for _, r in df.iterrows():
                        cp.write_row((r.setpoint, r.chw, lab, r.it_mwh, r.cooling_mwh, r.total_mwh, r.pue, r.mean_inlet_c))
            ts = pd.date_range("2025-01-01", periods=len(lo), freq="10min", tz="UTC")
            with conn.cursor().copy("COPY sim_steps (ts, setpoint, outdoor_c, it_kw, cooling_kw, server_fans_kw, chiller_kw, inlet_c, pue) FROM STDIN") as cp:
                for sp in (20.0, 24.0, 30.0):
                    df = runs[(sp, 5.0)]
                    for t, r in zip(ts, df.itertuples()):
                        cp.write_row((t, sp, float(r.outdoor_temperature), r.it_w / 1e3, r.cooling_w / 1e3, r.server_fans_w / 1e3,
                                      r.chiller_electricity_rate / 1e3, float(r.max_inlet_c), float(r.pue)))
            conn.commit()
        print("[ok] simulation results written to tables sim_grid and sim_steps")


if __name__ == "__main__":
    main()
