# Executed model comparison

Four hourly series; 8,060 feature rows, 2026-09-08T00:00:00+00:00 to 2026-11-30T22:00:00+00:00. Each model has 403 test targets per series. These are country-level systems and retrospective revised electricity data; historical production availability is not certified.

MAE in MW (lower is better). Model configurations were chosen using the chronological validation block; this table reports the untouched test block.

| Series | Weekly baseline | Earlier quantile model | LightGBM no weather | LightGBM weather | TFT weather |
|---|---:|---:|---:|---:|---:|
| de_load | 3,190.2 | 4,558.1 | 4,728.5 | 4,699.2 | 4,474.2 |
| de_wind_solar | 17,631.9 | 10,450.2 | 11,213.9 | 7,080.9 | 10,374.1 |
| fr_load | 4,856.0 | 10,776.5 | 10,764.8 | 9,900.5 | 9,795.2 |
| fr_wind_solar | 8,384.7 | 5,602.3 | 5,651.8 | 3,931.4 | 3,623.6 |

Weather improves renewable forecasts substantially within this holdout. The weekly load baseline remains strongest for both countries. Do not choose a replacement for the baseline solely because it is more complex.

## Calibration

- de_load: nominal 90% coverage was 76.2%; mean interval width 13,888 MW.
- de_wind_solar: nominal 90% coverage was 86.8%; mean interval width 25,664 MW.
- fr_load: nominal 90% coverage was 73.7%; mean interval width 27,416 MW.
- fr_wind_solar: nominal 90% coverage was 76.7%; mean interval width 11,363 MW.

Several intervals under-cover substantially. Conformal adjustment here does not establish a coverage guarantee under seasonal drift. The TFT was actually trained on CPU with quantile loss; validation early stopping completed 10 epochs. It is a small research comparison, not an exhaustive architecture search.

## Uncertainty and evidence

`comparisons.json` reports paired daily block-bootstrap differences in MAE. Its intervals are exploratory because the test period contains few days; no family-wise significance claim is made. `predictions.csv` contains each model output, origin, actual and calibrated interval. `forecast_comparison.svg` plots the saved evidence. `summary.json` records partitions, tuning choices, environment and limitations.
