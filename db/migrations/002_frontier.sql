-- ORNL Frontier supercomputer, 2023, 10-minute steps (Figshare 24391240)
CREATE TABLE IF NOT EXISTS frontier (
    ts             TIMESTAMPTZ PRIMARY KEY,
    it_mw          DOUBLE PRECISION,   -- Frontier compute power
    acc_mw         DOUBLE PRECISION,   -- facility accessory power (cooling, pumps, ...)
    total_mw       DOUBLE PRECISION,
    pue            DOUBLE PRECISION,
    supply_c       DOUBLE PRECISION,   -- coolant supply temperature (from cooling towers)
    return_avg_c   DOUBLE PRECISION,
    flow_gpm       DOUBLE PRECISION,
    waste_heat_mw  DOUBLE PRECISION
);
SELECT create_hypertable('frontier', 'ts', if_not_exists => TRUE, migrate_data => TRUE);

CREATE TABLE IF NOT EXISTS frontier_pred (
    ts             TIMESTAMPTZ PRIMARY KEY,
    actual_mw      DOUBLE PRECISION,
    persistence_mw DOUBLE PRECISION,
    twin_mw        DOUBLE PRECISION,
    split          TEXT
);
