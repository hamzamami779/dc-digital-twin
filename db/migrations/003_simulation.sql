-- Step 4: simulated air-cooled hall in Paris (Sinergym / EnergyPlus)
CREATE TABLE IF NOT EXISTS sim_grid (
    setpoint DOUBLE PRECISION, chw DOUBLE PRECISION, servers TEXT,   -- 'simulator' or 'measured'
    it_mwh DOUBLE PRECISION, cooling_mwh DOUBLE PRECISION, total_mwh DOUBLE PRECISION,
    pue DOUBLE PRECISION, mean_inlet_c DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS sim_steps (
    ts TIMESTAMPTZ NOT NULL, setpoint DOUBLE PRECISION,
    outdoor_c DOUBLE PRECISION, it_kw DOUBLE PRECISION, cooling_kw DOUBLE PRECISION,
    server_fans_kw DOUBLE PRECISION, chiller_kw DOUBLE PRECISION, inlet_c DOUBLE PRECISION, pue DOUBLE PRECISION
);
SELECT create_hypertable('sim_steps', 'ts', if_not_exists => TRUE);
