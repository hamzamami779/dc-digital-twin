"""
Load the NREL/NLR ESIF data center files into TimescaleDB.

    python loader/load_esif.py --inspect     # only look at the files, load nothing
    python loader/load_esif.py               # inspect + load into the database

By default it looks in the data/ folder for:
    *PUE*.parquet       ESIF power metrics   -> table esif_power
    *outside*.parquet   ESIF weather station -> table esif_weather
"""
import argparse
import glob
import io
import os
import sys

import pandas as pd

DEFAULT_DSN = os.environ.get(
    "DCTWIN_DSN", "postgresql://dctwin:dctwin_local@localhost:5432/dctwin"
)
POWER_COLS = ["it_power_kw", "cooling_kw", "pump_kw", "hvac_kw",
              "plug_and_light_kw", "pue", "ere", "energy_reuse"]

# Physical limits used to remove sensor glitches (values outside become empty).
# Chosen well beyond the 99.9th percentile seen in the ESIF data (Dec 2026 check).
LIMITS = {
    "it_power_kw":       (50, 6000),
    "cooling_kw":        (0, 500),
    "pump_kw":           (0, 300),
    "hvac_kw":           (0, 1000),
    "plug_and_light_kw": (0, 50),
    "pue":               (1.0, 2.0),
    "ere":               (0.0, 2.0),
    "temp_c":            (-40, 45),
    "rh_pct":            (0, 100),
}
FIRST_VALID_DATE = "2015-01-01"   # drops bogus 1970 timestamps


def clean(df, label):
    """Remove impossible values and timestamps, and report what was removed."""
    before = len(df)
    df = df[df.ts >= pd.Timestamp(FIRST_VALID_DATE, tz="UTC")].copy()
    if len(df) < before:
        print(f"[clean] {label}: dropped {before - len(df):,} rows dated before {FIRST_VALID_DATE}")
    for col, (lo, hi) in LIMITS.items():
        if col in df.columns and df[col].notna().any():
            bad = df[col].notna() & ((df[col] < lo) | (df[col] > hi))
            if bad.any():
                df.loc[bad, col] = None
                print(f"[clean] {label}: {col}: {bad.sum():,} values outside [{lo}, {hi}] set empty")
    return df


# ---------------------------------------------------------------- helpers
def find_file(data_dir, pattern, label):
    matches = sorted(glob.glob(os.path.join(data_dir, pattern)))
    if not matches:
        sys.exit(f"[error] No {label} file matching '{pattern}' in {data_dir}. "
                 f"Copy the downloaded file there or pass its path explicitly.")
    return matches[0]


def to_timestamp(series, tz):
    """Parse a timestamp column that may be datetime, text or epoch numbers."""
    if pd.api.types.is_numeric_dtype(series):
        top = series.dropna().abs().median()
        unit = "ns" if top > 1e17 else "us" if top > 1e14 else "ms" if top > 1e11 else "s"
        ts = pd.to_datetime(series, unit=unit, utc=True)
    else:
        ts = pd.to_datetime(series, utc=False, errors="coerce")
        if ts.dt.tz is None:
            ts = ts.dt.tz_localize(tz, ambiguous="NaT", nonexistent="NaT")
        ts = ts.dt.tz_convert("UTC")
    return ts


def pick_ts_column(df):
    for name in df.columns:
        if name.lower() in ("ts", "time", "timestamp", "datetime", "_time"):
            return name
    for name in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[name]):
            return name
    sys.exit(f"[error] Could not find a timestamp column in {list(df.columns)}")


def describe(df, ts_col, label):
    ts = df[ts_col]
    step = ts.sort_values().diff().dropna()
    print(f"\n=== {label} ===")
    print(f"rows: {len(df):,}   columns: {list(df.columns)}")
    print(f"from {ts.min()}  to  {ts.max()}")
    if len(step):
        print(f"typical step between rows: {step.median()}  "
              f"(largest gap: {step.max()})")
    nulls = (df.isna().mean() * 100).round(1)
    print("missing values (%):", nulls[nulls > 0].to_dict() or "none")
    num = df.select_dtypes("number")
    if not num.empty:
        print(num.describe().T[["mean", "min", "max"]].round(3).to_string())


def copy_into(conn, table, df):
    cols = list(df.columns)
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE {table};")
        with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN WITH (FORMAT csv)") as cp:
            chunk = 200_000
            for start in range(0, len(df), chunk):
                buf = io.StringIO()
                df.iloc[start:start + chunk].to_csv(buf, index=False, header=False,
                                                    date_format="%Y-%m-%dT%H:%M:%S%z")
                cp.write(buf.getvalue())
    conn.commit()
    print(f"[ok] {len(df):,} rows loaded into {table}")


# ---------------------------------------------------------------- readers
def read_power(path, tz):
    raw = pd.read_parquet(path)
    ts_col = pick_ts_column(raw)
    describe(raw, ts_col, f"POWER  {os.path.basename(path)}")
    lower = {c.lower(): c for c in raw.columns}
    out = pd.DataFrame({"ts": to_timestamp(raw[ts_col], tz)})
    for col in POWER_COLS:
        out[col] = pd.to_numeric(raw[lower[col]], errors="coerce") if col in lower else None
    missing = [c for c in POWER_COLS if c not in lower]
    if missing:
        print(f"[warn] columns not found, left empty: {missing}")
    return out.dropna(subset=["ts"])


def read_weather(path, tz, temp_unit):
    raw = pd.read_parquet(path)
    ts_col = pick_ts_column(raw)
    describe(raw, ts_col, f"WEATHER  {os.path.basename(path)}")
    cols = [c for c in raw.columns if c != ts_col]
    temp = next((c for c in cols if "temp" in c.lower() and "dew" not in c.lower()), None)
    rh = next((c for c in cols if "humid" in c.lower() or c.lower() in ("rh", "rh_pct")
               or c.lower().startswith("rh_") or c.lower().endswith("_rh")), None)
    if temp is None:
        sys.exit(f"[error] No temperature column found in {cols}. "
                 f"Edit read_weather() with the right name.")
    t = pd.to_numeric(raw[temp], errors="coerce")
    if temp_unit == "auto":
        temp_unit = "F" if ("f" in temp.lower().split("_")[-1:] or t.median() > 35) else "C"
    if temp_unit == "F":
        t = (t - 32) * 5 / 9
    print(f"[info] temperature column '{temp}' read as {temp_unit} -> stored in degC; "
          f"humidity column: '{rh}'")
    out = pd.DataFrame({"ts": to_timestamp(raw[ts_col], tz), "temp_c": t})
    out["rh_pct"] = pd.to_numeric(raw[rh], errors="coerce") if rh else None
    return out.dropna(subset=["ts"])


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--power", help="path to the ESIF power parquet file")
    ap.add_argument("--weather", help="path to the ESIF weather parquet file")
    ap.add_argument("--tz", default="UTC",
                    help="time zone of timestamps that have none (default UTC; "
                         "try America/Denver if the daily pattern looks shifted)")
    ap.add_argument("--temp-unit", choices=["auto", "F", "C"], default="F",
                    help="unit of the weather temperature (NREL documents degF)")
    ap.add_argument("--inspect", action="store_true", help="only describe the files")
    ap.add_argument("--dsn", default=DEFAULT_DSN)
    args = ap.parse_args()

    power_path = args.power or find_file(args.data_dir, "*PUE*.parquet", "power")
    weather_path = args.weather or find_file(args.data_dir, "*outside*.parquet", "weather")

    power = clean(read_power(power_path, args.tz), "power")
    weather = clean(read_weather(weather_path, args.tz, args.temp_unit), "weather")

    if args.inspect:
        print("\nInspect only: nothing was loaded.")
        return

    import psycopg
    with psycopg.connect(args.dsn) as conn:
        copy_into(conn, "esif_power", power)
        copy_into(conn, "esif_weather", weather)
    # Rebuild the 15-minute averages Grafana reads (must run outside a transaction)
    with psycopg.connect(args.dsn, autocommit=True) as conn:
        for view in ("power_15min", "weather_15min"):
            conn.execute(f"CALL refresh_continuous_aggregate('{view}', NULL, NULL);")
            print(f"[ok] refreshed {view}")
    print(f"\nDone. Data covers {power.ts.min():%Y-%m-%d} to {power.ts.max():%Y-%m-%d}.")
    print("Open Grafana at http://localhost:3000 and set the time picker to that range.")


if __name__ == "__main__":
    main()
