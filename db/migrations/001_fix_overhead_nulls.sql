-- overhead_kw and pue_calc are now empty (not 0) when no power data exists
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
