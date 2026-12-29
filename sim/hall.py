"""
Air-cooled data hall simulated with Sinergym + EnergyPlus (chilled-water plant,
air economizer, evaporative coolers, cooling tower) - the "2ZoneDataCenterHVAC_wEconomizer_CW" model.

run_year(cooling_setpoint, chw_supply, weather) simulates one year at 10-minute steps and
returns a DataFrame with weather, temperatures and every electricity rate (W),
including the IT equipment (CPU + server fans + UPS), so PUE and total energy can be computed.
A policy can be a pair of constants or a function(obs_dict) -> (setpoint, chw).
"""
import os
import logging

import gymnasium as gym
import numpy as np
import pandas as pd
import sinergym  # noqa: F401  (registers the environments)

ENV_ID = "Eplus-datacenter_cw-mixed-continuous-v1"
HVAC_PARTS = ["chiller_electricity_rate", "cw_pump_electricity_rate", "condenser_pump_electricity_rate",
              "east_fan_electricity_rate", "west_fan_electricity_rate", "cooling_tower_fan_electricity_rate",
              "cooling_tower_basin_heater_electricity_rate", "east_dec_electricity_rate", "east_iec_electricity_rate",
              "west_dec_electricity_rate", "west_iec_electricity_rate"]
ITE_VARS = {
    "ITE CPU Electricity Rate": {"variable_names": ["east_ite_cpu_w", "west_ite_cpu_w"],
                                 "keys": ["EastDataCenter_Equip", "WestDataCenter_Equip"]},
    "ITE Fan Electricity Rate": {"variable_names": ["east_ite_fan_w", "west_ite_fan_w"],
                                 "keys": ["EastDataCenter_Equip", "WestDataCenter_Equip"]},
    "ITE UPS Electricity Rate": {"variable_names": ["east_ite_ups_w", "west_ite_ups_w"],
                                 "keys": ["EastDataCenter_Equip", "WestDataCenter_Equip"]},
    "ITE Air Inlet Dry-Bulb Temperature": {"variable_names": ["east_inlet_c", "west_inlet_c"],
                                           "keys": ["EastDataCenter_Equip", "WestDataCenter_Equip"]},
}


def make_env(weather=None, name="run"):
    spec = gym.spec(ENV_ID)
    variables = dict(spec.kwargs["variables"])
    for var, cfg in ITE_VARS.items():
        for name_, key in zip(cfg["variable_names"], cfg["keys"]):
            variables[name_] = (var, key)
    kwargs = {"variables": variables, "env_name": name}
    if weather:
        kwargs["weather_files"] = [weather]
    logging.getLogger("sinergym").setLevel(logging.ERROR)
    return gym.make(ENV_ID, **kwargs)


def run_year(policy=(24.0, 7.0), weather=None, name="run", max_steps=None):
    env = make_env(weather, name)
    names = env.get_wrapper_attr("observation_variables")
    obs, _ = env.reset()
    rows, n = [], 0
    while True:
        o = dict(zip(names, obs))
        act = policy(o) if callable(policy) else policy
        obs, _, term, trunc, _ = env.step(np.array(act, dtype=np.float32))
        o = dict(zip(names, obs)); o["act_setpoint"], o["act_chw"] = act
        rows.append(o); n += 1
        if term or trunc or (max_steps and n >= max_steps):
            break
    env.close()
    df = pd.DataFrame(rows)
    df["it_w"] = df[[c for c in df if c.endswith(("_ite_cpu_w", "_ite_fan_w", "_ite_ups_w"))]].sum(axis=1)
    df["server_fans_w"] = df[["east_ite_fan_w", "west_ite_fan_w"]].sum(axis=1)
    df["cooling_w"] = df[HVAC_PARTS].sum(axis=1)
    df["pue"] = (df["it_w"] + df["cooling_w"]) / df["it_w"]
    df["max_inlet_c"] = df[["east_inlet_c", "west_inlet_c"]].max(axis=1)
    return df


def summary(df):
    h = 1 / 6  # hours per 10-minute step
    it, cool = df["it_w"].sum() * h / 1e6, df["cooling_w"].sum() * h / 1e6  # MWh
    return {"it_mwh": round(it, 1), "cooling_mwh": round(cool, 1), "total_mwh": round(it + cool, 1),
            "server_fans_mwh": round(df["server_fans_w"].sum() * h / 1e6, 1),
            "pue": round((it + cool) / it, 4),
            "hours_inlet_above_27c": round(float((df["max_inlet_c"] > 27).sum() * h), 1),
            "max_inlet_c": round(float(df["max_inlet_c"].max()), 2)}
