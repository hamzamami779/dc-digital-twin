"""
Load the 15-minute ESIF dataset and build the model features.

Two sources give the same table:
  - "db":      reads the esif_15min view from TimescaleDB (what runs on your PC)
  - "parquet": rebuilds the same 15-minute averages from the raw files in data/
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "loader"))

DSN = os.environ.get("DCTWIN_DSN", "postgresql://dctwin:dctwin_local@localhost:5432/dctwin")
OVERHEAD_PARTS = ["cooling_kw", "pump_kw", "hvac_kw", "plug_and_light_kw"]


def load_15min(source="db"):
    if source == "db":
        import psycopg
        with psycopg.connect(DSN) as conn:
            df = pd.read_sql("SELECT * FROM esif_15min ORDER BY bucket", conn)
        df["bucket"] = pd.to_datetime(df["bucket"], utc=True)
        # regular 15-minute grid: missing steps become empty rows, so that
        # "N rows earlier" always means the same time span
        return df.set_index("bucket").asfreq("15min")

    import load_esif as L  # reuse the exact cleaning rules of the loader
    data = os.path.join(ROOT, "data")
    p = L.clean(L.read_power(L.find_file(data, "*PUE*.parquet", "power"), "UTC"), "power")
    w = L.clean(L.read_weather(L.find_file(data, "*outside*.parquet", "weather"), "UTC", "F"), "weather")
    p = p.set_index("ts").resample("15min").mean()
    w = w.set_index("ts").resample("15min").mean()
    df = p.join(w, how="left")
    has = df[OVERHEAD_PARTS].notna().any(axis=1)
    df["overhead_kw"] = df[OVERHEAD_PARTS].fillna(0).sum(axis=1).where(has)
    df["pue_calc"] = ((df["it_power_kw"] + df["overhead_kw"]) / df["it_power_kw"]).where(df["it_power_kw"] > 0)
    df.index.name = "bucket"
    return df


def wet_bulb_c(t_c, rh):
    """Stull (2011) approximation of wet-bulb temperature, valid for RH 5-99 %."""
    rh = np.clip(rh, 5, 99)
    return (t_c * np.arctan(0.151977 * np.sqrt(rh + 8.313659))
            + np.arctan(t_c + rh) - np.arctan(rh - 1.676331)
            + 0.00391838 * rh ** 1.5 * np.arctan(0.023101 * rh) - 4.686035)


FEATURES = [
    "it_power_kw", "it_mean_24h", "it_mean_7d", "it_change_1h",
    "temp_c", "rh_pct", "wetbulb_c", "temp_mean_24h",
    "hour_sin", "hour_cos", "doy_sin", "doy_cos", "weekday",
]


def make_features(df):
    """Inputs the model may use: IT load, weather and calendar. No past overhead
    values are used, so the model works as a 'what-if' twin, not a forecaster."""
    out = df.copy()
    out["wetbulb_c"] = wet_bulb_c(out["temp_c"], out["rh_pct"])
    out["it_mean_24h"] = out["it_power_kw"].rolling("24h", min_periods=48).mean()
    out["it_mean_7d"] = out["it_power_kw"].rolling("7D", min_periods=300).mean()
    out["it_change_1h"] = out["it_power_kw"] - out["it_power_kw"].shift(4)
    out["temp_mean_24h"] = out["temp_c"].rolling("24h", min_periods=48).mean()
    idx = out.index
    hour = idx.hour + idx.minute / 60
    out["hour_sin"], out["hour_cos"] = np.sin(2 * np.pi * hour / 24), np.cos(2 * np.pi * hour / 24)
    doy = idx.day_of_year
    out["doy_sin"], out["doy_cos"] = np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)
    out["weekday"] = idx.day_of_week
    return out
