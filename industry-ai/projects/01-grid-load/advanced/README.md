# Weather-aware regional load and wind/solar forecasting

This extension executes the requested weather integration, regional/renewable models, LightGBM/TFT comparisons and tested inference API. “Regional” means **Germany and France as country-level electricity systems**. It does not mean subnational UK network areas. The original GB benchmark remains in the parent directory.

## Data and forecast contract

- Grid: [Fraunhofer ISE Energy-Charts public power API](https://api.energy-charts.info/), Germany and France, 1 September–30 November 2026. Load and the sum of solar, onshore wind and offshore wind are separate targets in MW. Four complete quarter-hours are averaged into each hourly MW observation; power values are not summed as energy. Each series is validated for gaps, duplicates, non-finite and negative values.
- Weather: [Open-Meteo Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api), fixed **48-hour-ahead** forecasts of temperature, 10m wind speed and shortwave radiation, averaged across Berlin/Hamburg or Paris/Lyon. These are modest spatial proxies rather than capacity-weighted national meteorology. Observed future weather is never a model covariate.
- Forecast: a direct 24-hour-ahead estimate for one hourly interval. Inputs include 49-hour and 168-hour historical power lags and UTC calendar features. The API requires lag observation/availability timestamps and weather issuance/validity timestamps.
- Snapshots are compressed, checksummed and accompanied by original URLs and UTC retrieval timestamps. `results/panel.csv` is reproducible from the four cached responses. DuckDB materialisation is generated locally by the experiment.

**Historical availability limitation:** electricity responses are retrospective revised series without a publication/revision ledger. The lag design and 48-hour split purges limit obvious future leakage, but cannot certify what electricity values a live operator actually knew at each historic origin. Open-Meteo lead times describe model forecast lead, not proven dissemination latency. This is a retrospective research benchmark, not an as-of production backtest.

## Models and evaluation

Five models share the same four series and held-out timestamps: weekly seasonal baseline; scikit-learn quantile boosting without weather; LightGBM without weather; LightGBM with weather; and the actual `pytorch_forecasting.TemporalFusionTransformer` with weather. LightGBM selects between 7 and 15 leaves using validation MAE only. Quantile models estimate 0.05, 0.50 and 0.95.

The CPU TFT uses a 24-step encoder, one-step decoder, hidden size 16, two attention heads and quantile loss. Its decoder represents the directly modelled 24-hour horizon. The target is a training label and is absent from encoder/decoder input variables; only origin-available lag, calendar and forecast features enter. Training-derived normalisation and validation-only early stopping are used.

Chronological boundaries are 50% training, 15% validation, 15% calibration and 20% testing, with 48-hour label purges before each subsequent block. Calibration widens intervals using held-out nonconformity scores; no test label sets model parameters, thresholds or calibration. Time dependence means nominal 90% coverage is not guaranteed. Metrics include MAE, pinball loss, coverage and width; paired daily block bootstrap intervals compare weather LightGBM with each alternative. The short test period and single seasonal holdout limit inference. This is not an exhaustive hyperparameter or annual robustness study.

Generated evidence: `results/metrics.csv`, `results/comparisons.json`, `results/summary.json`, `results/predictions.csv`, and `results/forecast_comparison.svg`. Both positive and negative comparisons are retained. `artifacts/` contains fitted LightGBM text models and the actual trained TFT checkpoint. API inference serves the weather LightGBM models; TFT is evaluated offline, not exposed as an API choice.

## Reproduce

Use Python 3.12. From this directory:

```bash
python -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-train.txt
python -m grid_forecast --offline --epochs 15
python -m unittest discover -s tests
python smoke_http.py
python validate_tft.py
```

Omit `--offline` to refresh the provider snapshots for the configured dates. Refreshing an upstream revised series can change results; keep the committed checksums for exact input reproduction. CPU training determinism is requested, but numerical variation across hardware/library builds remains possible. Checkpoint loaders are used only for this repository's generated research artifact; the public API uses LightGBM text models and validates file checksums.

## Run the API

```bash
python -m pip install -r requirements-api.txt
uvicorn grid_forecast.api:app --host 127.0.0.1 --port 8000
curl http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/v1/forecast \
  -H 'Content-Type: application/json' --data-binary @results/example_request.json
```

Open `/docs` for the generated OpenAPI UI. Requests must specify `de`/`fr`, `load`/`wind_solar`, timezone-aware origin/target timestamps exactly 24 hours apart, matching historical lag timestamps, availability no later than origin, and a fixed 48-hour-lead weather forecast. Unknown fields, missing fields, invalid numbers and unsupported regions are rejected. The model version's training/calibration dates are returned; this service does not silently fetch input data, retrain or claim that old models are suitable for future conditions.

The Dockerfile packages inference only, uses a non-root user and installs the LightGBM OpenMP dependency. The local Uvicorn HTTP process and request validation are tested; container build and public cloud deployment must be verified separately. Twelve tests cover API/evaluation prediction parity for all four series, schema/time validation, checksum corruption, missing grid intervals and chronological partitions. `validate_tft.py` perturbs all target labels in a small held-out sample and confirms unchanged TFT predictions, testing that target labels do not enter inference. `smoke_http.py` measures 100 sequential local requests after five warmups; its latency is a development observation, not a production guarantee.

## Attribution and scope remaining

Electricity data: **Energy-Charts.info, Fraunhofer ISE**, [API documentation and CC BY 4.0 terms](https://api.energy-charts.info/). Weather data: **Open-Meteo**, [CC BY 4.0 attribution and API terms](https://open-meteo.com/en/terms). Preserve provider attribution and source provenance when reusing the snapshots. Provider licences govern data independently of the code.

Outstanding for the entire original Project 01: subnational regional load, wider geographical/year-round and prospective validation, direct credentialed ENTSO-E/EIA adapters, an electricity as-of publication ledger, operationally constrained dispatch validation and public hosting. No live grid dispatch, production readiness or demonstrated real-world reserve savings are claimed.

## Final research release

[Live demonstration](https://christian-grid-intelligence.fastcocoa39.chatgpt.site) (owner-private) · [Final case study](CASE_STUDY.md).

The finishing pass adds a full year of input data, seven monthly rolling folds, residual load modelling, seven-day block-bootstrap uncertainty, a separate annual German TFT holdout, a capacity/ramp/reserve-constrained simulator with 27 sensitivity scenarios, and deployed inference/dashboard. See `annual/` for all data, fitted final-fold models and results. Nineteen Python tests and 84 Python/edge prediction-parity cases pass.

To serve the final rolling-fold registry with Python:

```bash
GRID_ARTIFACT_DIR=annual/serving uvicorn grid_forecast.api:app --host 127.0.0.1 --port 8000
```

This is a bounded research release. UK subnational measurements remain blocked by provider access errors; historical electricity revision availability and prospective operating performance remain unverified. No real reserve savings are claimed.
