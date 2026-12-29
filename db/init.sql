-- Runs automatically the first time the database container starts.
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- Real power data from the NREL/NLR ESIF data center (one row per timestamp)
CREATE TABLE IF NOT EXISTS esif_power (
    ts                 TIMESTAMPTZ      NOT NULL,
    it_power_kw        DOUBLE PRECISION,
    cooling_kw         DOUBLE PRECISION,
    pump_kw            DOUBLE PRECISION,
    hvac_kw            DOUBLE PRECISION,
    plug_and_light_kw  DOUBLE PRECISION,
    pue                DOUBLE PRECISION,
    ere                DOUBLE PRECISION,   -- Energy Reuse Effectiveness
    energy_reuse       DOUBLE PRECISION    -- only filled from Aug 2023
);
SELECT create_hypertable('esif_power', 'ts', if_not_exists => TRUE);

-- Outdoor weather station at the same site
CREATE TABLE IF NOT EXISTS esif_weather (
    ts         TIMESTAMPTZ      NOT NULL,
    temp_c     DOUBLE PRECISION,
    rh_pct     DOUBLE PRECISION
);
SELECT create_hypertable('esif_weather', 'ts', if_not_exists => TRUE);

-- 15-minute averages, precomputed by TimescaleDB (continuous aggregates) so that
-- Grafana stays fast even over several years of data. The loader refreshes them.
CREATE MATERIALIZED VIEW IF NOT EXISTS power_15min
WITH (timescaledb.continuous) AS
SELECT time_bucket('15 minutes', ts) AS bucket,
       avg(it_power_kw)       AS it_power_kw,
       avg(cooling_kw)        AS cooling_kw,
       avg(pump_kw)           AS pump_kw,
       avg(hvac_kw)           AS hvac_kw,
       avg(plug_and_light_kw) AS plug_and_light_kw,
       avg(pue)               AS pue,
       avg(ere)               AS ere,
       avg(energy_reuse)      AS energy_reuse
FROM esif_power
GROUP BY bucket
WITH NO DATA;

CREATE MATERIALIZED VIEW IF NOT EXISTS weather_15min
WITH (timescaledb.continuous) AS
SELECT time_bucket('15 minutes', ts) AS bucket,
       avg(temp_c) AS temp_c,
       avg(rh_pct) AS rh_pct
FROM esif_weather
GROUP BY bucket
WITH NO DATA;

-- Power and weather joined on time.
-- overhead_kw = everything that is not IT (what the ML model will predict in step 2).
-- pue_calc lets you check the published PUE against the meter values.
CREATE OR REPLACE VIEW esif_15min AS
SELECT p.bucket,
       p.it_power_kw, p.cooling_kw, p.pump_kw, p.hvac_kw, p.plug_and_light_kw,
       p.pue, p.ere, p.energy_reuse,
       CASE WHEN num_nonnulls(p.cooling_kw, p.pump_kw, p.hvac_kw, p.plug_and_light_kw) > 0 THEN
         coalesce(p.cooling_kw,0) + coalesce(p.pump_kw,0) + coalesce(p.hvac_kw,0)
         + coalesce(p.plug_and_light_kw,0)
       END                                                       AS overhead_kw,
       CASE WHEN p.it_power_kw > 0
             AND num_nonnulls(p.cooling_kw, p.pump_kw, p.hvac_kw, p.plug_and_light_kw) > 0 THEN
         (p.it_power_kw + coalesce(p.cooling_kw,0) + coalesce(p.pump_kw,0)
          + coalesce(p.hvac_kw,0) + coalesce(p.plug_and_light_kw,0)) / p.it_power_kw
       END                                                       AS pue_calc,
       w.temp_c, w.rh_pct
FROM power_15min p
LEFT JOIN weather_15min w USING (bucket);
