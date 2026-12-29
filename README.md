# Data center digital twin — real data, ML and EnergyPlus simulation

A personal end-to-end project on data center energy: **10 years of real operating data** (NREL ESIF) and a **second real site** (ORNL Frontier) in a TimescaleDB + Grafana stack, **machine-learning models of non-IT power** validated on unseen periods, and an **EnergyPlus / Sinergym simulation of an air-cooled hall in Paris** to study cooling setpoints.

![ESIF dashboard](docs/images/esif_dashboard_overview.png)

## Highlights

- **Real data pipeline** — 4.6 M power rows + 4 M weather rows (1-minute, Nov 2015 → Aug 2025) cleaned and loaded into TimescaleDB, 15-minute continuous aggregates, three provisioned Grafana dashboards, PNG export through the Grafana image renderer. Everything runs with Docker Compose.
- **Data findings** — two structural changes at ESIF: a new supercomputer (IT ≈1.9 → 3.1 MW, Sep 2023) and an HVAC step (≈10 → 185 kW, Apr 2024) that no input variable explains. PUE spikes when IT load drops, because overhead is nearly fixed.
- **ML twin of non-IT power** — chronological test on 12 unseen months. Predicting the level directly failed on the new regime (tree models cannot extrapolate, R² < 0); predicting the change since the previous day fixed it (R² 0.90, PUE within ±0.01 for 94 % of steps). A separate cooling-tower model recovers physics on its own: free cooling, a steep rise above ~12–15 °C wet-bulb, and the winter pipe freeze-protection heaters.
- **Second site (Frontier, 2023)** — same approach: the twin cuts error by 38 % vs persistence (R² 0.52 vs −0.42, PUE within ±0.01 for 96 %). Compared with the published benchmark (arXiv 2601.02275), and shown that a random split inflates R² from 0.31 to 0.65 for the same model.
- **Paris simulation (Sinergym 3.12 + EnergyPlus 25.1)** — 24 simulated years of an air-cooled hall with economizer and chilled-water plant, Paris-Orly weather. Raising the room setpoint from 20 to 30 °C cuts cooling energy by 44 % and always improves PUE, but total energy depends on how much server power rises with inlet temperature. **Break-even ≈ 1.3 %/°C**: below it (measured servers: 0.35–0.5 %/°C), running warmer saves ≈3.5 % of total energy; above it (the simulator's servers: ≈10 %/°C) it costs more.

| | |
|---|---|
| ![PUE trap](docs/images/pue_trap.png) | ![Break-even](docs/images/break_even_sensitivity.png) |
| ![Model on unseen period](docs/images/overhead_actual_vs_pred.png) | ![What-if cooling](docs/images/whatif_cooling_vs_wetbulb.png) |

### Frontier dashboard (ORNL, 2023)

![Frontier dashboard](docs/images/frontier_dashboard.png)

### Simulated air-cooled hall, Paris (Sinergym + EnergyPlus)

![Paris simulation dashboard](docs/images/sim_paris_dashboard.png)

Cooling and chiller power are concentrated May–October; in winter the economizer does almost all the work. Total energy by setpoint (left) flips depending on the server model, while PUE (right) improves with every degree.

## Architecture

```mermaid
flowchart LR
    A[ESIF parquet<br/>NREL, 2015-2025] --> L[Python loader<br/>cleaning]
    B[Frontier xlsx<br/>ORNL, 2023] --> L
    S[Sinergym + EnergyPlus<br/>Paris-Orly weather] --> R[24 simulated years]
    L --> DB[(TimescaleDB<br/>hypertables +<br/>continuous aggregates)]
    R --> DB
    DB --> ML[scikit-learn models<br/>persistence vs twin]
    ML --> DB
    DB --> G[Grafana dashboards]
    G --> P[Image renderer<br/>PNG export]
```

## Quick start (Windows + Docker Desktop)

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and Python 3.10+.
2. Download the data files listed in [`data/README.md`](data/README.md) into `data/`.
3. Double-click, in order:

| Script | What it does |
|---|---|
| `RUN_STEP1.bat` | Starts TimescaleDB, Grafana and the renderer, creates the Python environment, cleans and loads ESIF (≈20 min) |
| `RUN_STEP2.bat` | Trains and evaluates the ESIF models, writes predictions to the DB |
| `RUN_STEP3.bat` | Loads Frontier, trains and evaluates the same models |
| `RUN_STEP4.bat` | Analyses the Paris simulations and loads them (simulations: see below) |
| `START.bat` | Everyday start: containers up, opens the dashboard |

Grafana: http://localhost:3000 (`admin` / `admin` on first login). The Paris simulations need Linux or Sinergym's Docker image: see [docs/STEPS.md](docs/STEPS.md#step-4-optimizing-the-room-setpoint-of-an-air-cooled-hall-in-paris-simulation).

## Repository layout

```
docker-compose.yml        TimescaleDB, Grafana, image renderer
db/                       schema, continuous aggregates, migrations
loader/load_esif.py       inspection + cleaning + loading of ESIF
ml/                       ESIF features and models (data.py, train_overhead.py), Frontier (frontier.py)
sim/                      Sinergym hall + IT power + PUE (hall.py), 24-year experiment (grid.py), analysis (analyze.py)
grafana/                  provisioned datasource and dashboards
results/                  metrics (JSON/CSV) and figures
scripts/, *.bat           one-click Windows scripts
docs/STEPS.md             detailed write-up of every step
```

## Data sources

- NLR (formerly NREL), *NLR HPC Facility Power Usage Effectiveness (PUE) Data*, DOI 10.7799/3015212 — CC BY 4.0.
- ORNL, *Dataset of Frontier supercomputer*, figshare 24391240, Scientific Data (2024).
- Paris-Orly TMYx 2011-2025 weather, climate.onebuilding.org.
- Server sensitivity to inlet temperature: arXiv 2509.26163. Frontier benchmark: arXiv 2601.02275.

## Author

Hamza Mami — final-year electrical engineering student (ENSTA Paris / Institut Polytechnique de Paris, Master M2 Science and Technology for Energy). Licence: MIT.
