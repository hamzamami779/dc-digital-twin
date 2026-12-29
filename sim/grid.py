"""
Simulate one year in Paris for each pair of constant setpoints and save the results.
    python sim/grid.py            -> results/sim/grid_summary.csv + results/sim/steps/*.parquet
"""
import itertools, os, sys
from multiprocessing import Pool

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
OUT = os.path.join(ROOT, "results", "sim")
PARIS = "FRA_IF_Paris-Orly.AP.071490_TMYx.2011-2025.epw"
SETPOINTS = [20, 22, 24, 26, 28, 30]      # room cooling setpoint (°C)
CHW = [5, 6.5, 8, 10]                     # chilled-water supply temperature (°C)
KEEP = ["month", "day_of_month", "hour", "outdoor_temperature", "outdoor_humidity", "act_setpoint", "act_chw",
        "it_w", "cooling_w", "server_fans_w", "max_inlet_c", "chiller_electricity_rate", "pue"]


def one(pair):
    import hall
    sp, chw = pair
    df = hall.run_year((sp, chw), weather=PARIS, name=f"grid_sp{sp}_chw{chw}")
    df[KEEP].astype("float32").to_parquet(os.path.join(OUT, "steps", f"sp{sp}_chw{chw}.parquet"))
    s = hall.summary(df); s.update(setpoint=sp, chw=chw)
    print("done", s, flush=True)
    return s


if __name__ == "__main__":
    os.makedirs(os.path.join(OUT, "steps"), exist_ok=True)
    import hall
    pairs = [p for p in itertools.product(SETPOINTS, CHW)
             if not os.path.exists(os.path.join(OUT, "steps", f"sp{p[0]}_chw{p[1]}.parquet"))]
    print(f"{len(pairs)} simulations to run", flush=True)
    if pairs:
        with Pool(int(os.environ.get("SIM_WORKERS", 3))) as pool:
            pool.map(one, pairs)
    rows = []   # summary rebuilt from every saved year (so the script can be resumed)
    for sp, chw in itertools.product(SETPOINTS, CHW):
        df = pd.read_parquet(os.path.join(OUT, "steps", f"sp{sp}_chw{chw}.parquet"))
        s = hall.summary(df); s.update(setpoint=sp, chw=chw); rows.append(s)
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "grid_summary.csv"), index=False)
    print("GRID_DONE")
