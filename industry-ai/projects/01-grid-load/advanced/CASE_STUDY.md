# Regional Grid Intelligence: research release

Christian Somtoo Obiechina · 1 December 2026

## Problem and delivered system

Forecast country-level hourly load and wind/solar generation 24 hours ahead, quantify uncertainty, and examine how forecast policies change reserve and shortage outcomes under explicit physical constraints. The release contains live hosted inference and an interactive evidence dashboard, a Python FastAPI reference, immutable input snapshots, trained LightGBM/TFT models, rolling experiments, tests and deployment source.

This is a completed bounded research demonstration. It does not establish production readiness, UK subnational forecasting or observed operational savings. The broader original specification retains those gaps.

## Data audit and forecast availability

One year of inputs spans November 2025–October 2026. After lag warmup and complete-case exclusions, 34,184 feature rows remain. Seven monthly test folds cover April–October 2026, with 5,135 hourly targets per series. A full year of inputs is not a full year of out-of-sample testing.

Fraunhofer ISE Energy-Charts provides load, solar, onshore wind and offshore wind. Annual French records change from hourly to quarter-hourly cadence and contain missing values. Native cadence is validated; incomplete hours are excluded. No target is interpolated. Lags are formed on a complete hourly index before exclusion so a missing hour cannot silently shorten a lag. See `annual/quality.json`; a common complete-telemetry filter also excludes load hours where renewable telemetry is incomplete.

Open-Meteo fixed 48-hour-lead archived weather supplies temperature, wind speed and radiation, averaged over two sites per country. The weather forecasts precede the 24-hour forecast origin. Electricity data are revised snapshots without a publication ledger, so historical as-of electricity availability cannot be independently certified. These are retrospective experiments.

## Evaluation design

Each monthly fold uses expanding training history, a preceding 30-day validation block, a later 30-day calibration block and the next calendar month as its test block. Forty-eight-hour purges separate the label blocks. LightGBM selects 7 or 15 leaves using validation MAE. A second candidate predicts deviations from the weekly seasonal baseline rather than raw load. The deployable policy selects weekly, level or residual forecasts using validation MAE only. Calibration adjusts quantile intervals before test issuance.

Seven-day moving-block bootstrap intervals compare paired daily errors. They are exploratory and do not correct for multiple comparisons. Monthly outcomes, selection records and individual predictions are retained. The original four-series TFT comparison remains, and an additional annual-input German TFT has a separate chronological holdout. No monthly rolling TFT result is claimed.

## Rolling results

| Series | Weekly MAE (MW) | Selected MAE (MW) | Point-estimate error reduction | Nominal 90% coverage |
|---|---:|---:|---:|---:|
| de_load | 2,521.1 | 2,416.4 | 4.2% | 92.2% |
| de_wind_solar | 11,017.2 | 7,173.0 | 34.9% | 89.1% |
| fr_load | 2,445.3 | 2,187.5 | 10.5% | 88.0% |
| fr_wind_solar | 3,304.5 | 2,562.0 | 22.5% | 90.7% |

Both load point estimates improve, but their paired uncertainty intervals include zero. The evidence for renewable improvements is stronger: both renewable error-difference intervals exclude zero in this exploratory analysis. French load coverage remains below nominal; dependent and drifting data do not inherit an automatic conformal guarantee.

| Series | Selected minus weekly MAE (MW) | Exploratory 95% block-bootstrap interval (MW) |
|---|---:|---:|
| de_load | -104.8 | [-241.9, 28.2] |
| de_wind_solar | -3,850.5 | [-4,889.1, -2,207.6] |
| fr_load | -257.7 | [-678.2, 165.6] |
| fr_wind_solar | -743.2 | [-1,079.2, -322.3] |

### Annual German TFT holdout

| Series | Model | MAE (MW) | Coverage |
|---|---|---:|---:|
| de_load | tft_weather | 1,905.0 | 98.2% |
| de_load | weekly_seasonal | 1,874.1 | 91.3% |
| de_wind_solar | tft_weather | 6,548.8 | 85.3% |
| de_wind_solar | weekly_seasonal | 14,011.3 | 68.8% |

The TFT reduces renewable error but still does not beat the weekly baseline for load. Its capacity, optimisation budget and training scope are documented; the architecture name is not evidence of superiority.

## Constrained dispatch experiment

A hypothetical aggregate fleet serves observed net load under a capacity bound, per-hour ramp limit and capped upward reserve. All policies start each matched episode at 50% fleet output. Capacity is derived from training net-load percentiles. Four forecast/reserve combinations separate point-forecast choice from reserve policy. Twenty-seven capacity/ramp/reserve-price scenarios are evaluated per fold and country. Thermal energy costs 70 illustrative units/MWh and unserved load 6,000 units/MWh.

| System | Forecast | Reserve policy | Reserved MWh | Unserved MWh | Cost units |
|---|---|---|---:|---:|---:|
| de | validation_selected | calibrated | 34,414,209 | 3,752,379 | 31,166,742,137 |
| de | validation_selected | fixed | 16,635,177 | 9,075,965 | 62,553,074,484 |
| de | weekly_seasonal | calibrated | 37,192,539 | 3,742,478 | 31,135,815,057 |
| de | weekly_seasonal | fixed | 15,673,947 | 17,681,080 | 113,555,179,202 |
| fr | validation_selected | calibrated | 35,841,330 | 31,461 | 12,830,892,392 |
| fr | validation_selected | fixed | 19,888,130 | 685,234 | 16,548,231,928 |
| fr | weekly_seasonal | calibrated | 39,030,536 | 91,084 | 13,216,349,768 |
| fr | weekly_seasonal | fixed | 19,346,912 | 2,853,175 | 29,398,714,023 |

The uncertainty-based policy uses more reserve than the fixed-percentage policy in this study. It generally avoids costly simulated shortages under the chosen penalties; that is not reserve-margin saving. Under Germany’s reference calibrated-reserve case, the selected forecast has slightly higher cost than the weekly forecast. The combination of forecast and reserve policy must therefore be assessed jointly. Sensitivity files retain adverse comparisons.

No monetary or real-grid benefit is claimed. The simulator omits network power flow, individual unit commitment, startup costs, outages, storage and market rules. A net-load envelope formed from marginal load/renewable intervals is not a calibrated joint interval.

## Serving and verification

The final October fold is exported without retraining on its test labels. The Python service and hosted JavaScript LightGBM tree evaluator share fitted models, calibration, feature order and timestamp validation. Eighty-four held-out examples have zero numerical difference between evaluators in the recorded audit. Invalid horizon, future observation, wrong weather issue time, unknown field, negative/non-finite input and altered artifact checks are included.

The hosted service exposes `/health`, `/evidence` and `POST /v1/forecast`; the dashboard calls the actual scoring endpoint. It displays historical examples and does not claim to fetch present-day telemetry. Inputs and model dates are shown. Source snapshots, models, unit/integration tests, Python HTTP smoke test and edge parity audit are reproducible. Browser visual verification was unavailable in this workspace; HTTP/Fetch behavior and artifact syntax were tested.

## Reproduce

From `advanced/`, install `requirements-train.txt` after the CPU Torch wheel, then run:

```bash
python -m grid_forecast.rolling
python -m grid_forecast.dispatch
python annual_tft.py
python export_serving.py
python -m unittest discover -s tests
node web/test-worker.mjs
```

The committed `annual/serving/python_predictions.json` records the Python reference outputs used by the edge audit. To rebuild those references, score `annual/serving/examples.json` through `Bundle(annual/serving)` before running the Node test. Re-running provider ingestion may change revised source values; offline cached checksums reproduce the recorded inputs.

## Release limits and unresolved requirements

- UK subnational measured demand: checked UK Power Networks and Northern Powergrid API requests returned HTTP 403. No estimated or synthetic regional demand was substituted.
- Electricity as-of revision ledger and prospective operating validation remain absent.
- ENTSO-E/EIA credentialed direct adapters, real operational integration and full network-constrained optimisation remain beyond this release.
- The deployed demonstration starts owner-private. Public portfolio code and evidence are available separately.
- This work is a portfolio research demonstration, not a peer-reviewed publication or validated operating system.

## Sources and attribution

- Energy-Charts.info / Fraunhofer ISE: https://api.energy-charts.info/ — CC BY 4.0 unless otherwise noted by the provider.
- Open-Meteo previous-runs forecasts: https://open-meteo.com/en/docs/previous-runs-api — provider attribution and usage terms apply.
- UK Power Networks: https://ukpowernetworks.opendatasoft.com/ — access failure recorded, data not used.
- Northern Powergrid: https://northernpowergrid.opendatasoft.com/ — access failure recorded, data not used.
