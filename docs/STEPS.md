# Detailed write-up, step by step

# Step 1: real data in TimescaleDB and Grafana

Load real data from the NREL/NLR ESIF data center into TimescaleDB and explore it in Grafana.

```
ESIF Parquet files  →  loader/load_esif.py  →  TimescaleDB  →  Grafana dashboard
```

## What's in this folder

| Path | What it is |
|---|---|
| `docker-compose.yml` | Starts the database (TimescaleDB) and Grafana |
| `db/init.sql` | Creates the tables, the 15-minute averages and the joined view `esif_15min` |
| `loader/load_esif.py` | Reads the ESIF files, checks them and loads them into the database |
| `grafana/` | Connects Grafana to the database and installs the "ESIF data center - overview" dashboard |
| `data/` | Put the downloaded files here |

## Steps (Windows)

**0. Install once:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) and Python 3.10+.

**1. Data files**

Download the 2 ESIF Parquet files (power and weather) and the Frontier Excel file into `data/` (see `data/README.md`).

**2. Start the database and Grafana**

Open a terminal in this folder (PowerShell) and run:
```
docker compose up -d
```
The first time, it downloads the images (a few minutes).

**3. Install the Python packages**
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

**4. Look at the files before loading them**
```
python loader/load_esif.py --inspect
```
This prints the date range, the time between rows, missing values and min/mean/max of each column. **Read it carefully**: the documentation doesn't give the date range or the sampling interval, so this is where you find out. If the weather temperature looks wrong (e.g. −20 °C in summer), rerun with `--temp-unit C`.

**5. Load the data**
```
python loader/load_esif.py
```
At the end it prints the period covered by the data.

**6. Open Grafana**

Go to http://localhost:3000 and log in with `admin` / `admin` (it will ask you to choose a new password). Open **Dashboards → Data center twin → ESIF data center - overview**. It opens on the full period (Nov 2015 – Aug 2025); zoom in by selecting a range on any graph.

## The dashboard

- **4 indicators:** average PUE, IT load, overhead (non-IT power) and outdoor temperature over the selected period
- **PUE over time:** the published PUE next to the PUE recalculated from the meters. They should overlap.
- **Power breakdown:** IT, cooling, pumps, HVAC, plugs and lights, stacked
- **Overhead vs outdoor temperature:** the relationship the ML model will learn in step 2

## What the ESIF data looks like (checked 29 Dec 2026)

- **Period:** 10 Nov 2015 → 29 Aug 2025, one reading per minute: about 4.6 million power rows and 4 million weather rows. Loading takes a few minutes.
- **IT load** roughly doubles in 2023 (≈1.2 MW → 2.1–2.7 MW), probably a new supercomputer. Keep this in mind when splitting train/test data in step 2.
- **PUE** median 1.033; 99% of values between 1.008 and 1.144.
- `energy_reuse` only exists from Aug 2023; `ere` (Energy Reuse Effectiveness) covers the whole period.
- **Cleaning done by the loader:** rows dated before 2015 are dropped (one bogus 1970 timestamp), and values outside physical limits (negative kW, PUE above 2, spikes of several MW) are set empty. About 0.02% of values are affected; the loader prints exactly how many.

## Useful to know

- Times are stored in UTC. If the daily pattern looks shifted, reload with `--tz America/Denver` (ESIF is in Colorado).
- `overhead_kw` = cooling + pumps + HVAC + plugs and lights. That's the target for the ML model, because PUE at this liquid-cooled site barely moves (≈ 1.04).
- To start from scratch: `docker compose down -v` deletes the database and Grafana data.
- The passwords in `docker-compose.yml` are for local use only.

## Data source

NLR (formerly NREL), "NLR HPC Facility Power Usage Effectiveness (PUE) Data", DOI 10.7799/3015212, licence CC BY 4.0. Cite it in your README on GitHub.

---

# Step 2: predicting the overhead (ML)

Run `RUN_STEP2.bat` (Docker must be running). It applies the database fixes, installs scikit-learn and matplotlib, trains the models, saves plots in `results/` and writes the predictions to the table `ml_overhead_pred`, shown in the Grafana panel "Model: overhead actual vs predicted".

**Split:** train on Jun 2016 → Aug 2024, test on Sep 2024 → Aug 2025 (never seen in training). No random split: the site changes over time.

**Results on the test period (Dec 2026 run):**

| Model | MAE (kW) | RMSE (kW) | R² | PUE within ±0.01 |
|---|---|---|---|---|
| Persistence (value 24 h before) | 6.72 | 11.41 | 0.898 | 94.3 % |
| Twin (24 h value + ML correction) | 6.74 | 11.16 | 0.902 | 93.6 % |
| Cooling-tower model alone (physics part) | 5.49 | – | 0.559 | – |

**What we learned from the data**
- Two site changes: IT load jumps from ~1.9 to ~3.1 MW in Sep 2023 (new supercomputer), and HVAC jumps from ~10 to ~185 kW in Apr 2024 while cooling and pumps don't change.
- At ESIF (warm-water liquid cooling, PUE ≈ 1.04) overhead is mostly operating baselines (pumps, HVAC). Weather drives only the cooling towers. That is why the ML only slightly beats persistence, and why step 4 uses a simulated air-cooled hall, where weather matters much more.
- Tree models cannot extrapolate: predicting the overhead level directly failed on the new regime (R² < 0). Predicting the change relative to the previous day fixed it.
- The cooling model learned real physics: flat at low wet-bulb (free cooling), steep rise above ~12–15 °C wet-bulb, more cooling at higher IT load, and a winter bump from the pipe freeze-protection heaters included in `cooling_kw` (`results/whatif_cooling_vs_wetbulb.png`).

**Files:** `ml/data.py` (dataset + features), `ml/train_overhead.py` (models, metrics, plots), `tools/migrate.py` (applies `db/migrations/*.sql`).

---

# Step 3: validation on a second real site (ORNL Frontier)

Run `RUN_STEP3.bat`. It creates the tables `frontier` and `frontier_pred`, loads the Excel file (all of 2023, 10-minute steps), trains the same kind of models, and adds the Grafana dashboard **"Frontier supercomputer - overview"** (link at the top of the ESIF dashboard).

Frontier has no weather columns, so the coolant **supply temperature** (set by the cooling towers, so it follows outdoor conditions) stands in for the weather. Target: facility accessory power (everything that is not compute). Train Jan–Sep 2023, test Oct–Dec 2023.

| Model (test Oct–Dec 2023) | MAE (kW) | R² | PUE within ±0.01 |
|---|---|---|---|
| Persistence (value 24 h before) | 71.8 | −0.415 | 83.4 % |
| **Twin (24 h value + ML correction)** | **44.8** | **0.515** | **96.1 %** |
| Surrogate from plant state only | 55.1 | 0.311 | 91.8 % |
| Same surrogate, *random* split | 33.3 | 0.649 | 97.2 % |
| Published benchmark (arXiv 2601.02275, split not stated) | 26.0 | – | 98.7 % |

**What this shows**
- The approach transfers: on Frontier, whose load changes much faster than ESIF's, the twin clearly beats persistence.
- A random split makes the same model look far better (R² 0.31 → 0.65) because it tests on moments right next to training ones. The chronological test is stricter and closer to real use; the published result is in the same range as our random-split score.

---

# Step 4: optimizing the room setpoint of an air-cooled hall in Paris (simulation)

ESIF and Frontier are liquid-cooled, so the weather barely matters there. An air-cooled colocation hall (like most of Data4's) is different. Step 4 simulates one with **Sinergym 3.12.2 + EnergyPlus 25.1**, using the model `2ZoneDataCenterHVAC_wEconomizer_CW` (two data halls of ≈110 kW IT, air economizer, evaporative coolers, chilled-water plant with cooling tower), and **Paris-Orly weather** (typical year TMYx 2011–2025, `data/weather/`, from climate.onebuilding.org).

Run `RUN_STEP4.bat` to analyse the 24 simulated years saved in `results/sim/steps/` (not in the repository: re-run `sim/grid.py` first), load them into the DB (tables `sim_grid`, `sim_steps`) and open the dashboard **"Simulated air-cooled hall - Paris"**.

**Experiment:** one full year (10-minute steps) for each constant pair of room cooling setpoint {20, 22, 24, 26, 28, 30 °C} × chilled-water temperature {5, 6.5, 8, 10 °C}. IT power includes CPU, server fans and UPS, so warmer rooms make the servers draw more.

**Results (Paris)**

| Room setpoint | Cooling (MWh/yr) | PUE | Total, simulator servers | Total, measured servers |
|---|---|---|---|---|
| 20 °C | 106 | 1.137 | **875** (best) | 875 |
| 30 °C | 60 (−44 %) | 1.053–1.076 | 1,174 (+34 %) | **844** (best, −3.5 %) |

- **The PUE trap:** PUE improves every time the room runs warmer, but total energy can rise, because server power grows with inlet temperature (`results/sim/pue_trap.png`).
- **The answer depends on the servers.** The simulator's servers draw ≈10 % more power per °C of inlet temperature; measured servers in two colocation sites draw only 0.35–0.5 %/°C (arXiv 2509.26163). With measured behaviour, 30 °C is best; with the simulator's, 20 °C is.
- **Break-even ≈ 1.3 %/°C** (`results/sim/break_even_sensitivity.png`): if a site's servers increase their power by less than that per °C of inlet temperature, running the room warmer saves energy overall. Measuring this sensitivity on real racks is the key input for the decision.
- The chilled-water temperature hardly changes anything in Paris: the economizer handles most of the year, and cooling is concentrated May–October (`results/sim/monthly_cooling.png`).

**Re-running the simulations (Linux):** EnergyPlus 25.1.0 (Ubuntu 22.04 build from the EnergyPlus GitHub releases), Python 3.12, `pip install sinergym==3.12.2`, set `EPLUS_PATH` and `PYTHONPATH` to the EnergyPlus folder, copy the Paris EPW into Sinergym's `data/weather/`, then run `python sim/grid.py` (resumable; ≈40 s per simulated year). On Windows, the same can be done inside Sinergym's Docker image. Files: `sim/hall.py` (environment + IT power + PUE), `sim/grid.py` (24-year experiment), `sim/analyze.py` (break-even, plots, DB).
