# Executed benchmark report

This experiment uses the publisher's **simulated BattLeDIM hydraulic benchmark** (CC BY 4.0), not real utility field measurements. No observations or leak labels were fabricated by this project. Real UCI plant observations and the USGS adapter are separate tasks and do not establish leak-detection accuracy.

## Locked chronological protocol

Fit scaler, seasonal template and LSTM on January–September 2018. Calibrate a fixed 99.5th-percentile threshold on October–December 2018, without leak labels. Freeze all settings before evaluating 2019. Fixed seed 42, 18 epochs, 24 hourly inputs, hidden size 24, latent size 8, Adam 0.002, Huber reconstruction loss. Training is **contaminated unsupervised training**: persistent background leaks are present; do not describe it as normal-only data. Raw five-minute observations become right-closed hourly means. Reject incomplete hours; never interpolate across gaps or use a future sample. Windows spanning the year boundary gap are rejected. This loses five-minute temporal resolution.

The largest absolute standardised endpoint residual across all features is the detection score. The pressure sensor with the largest residual is a triage location, not a predicted pipe or a causal hydraulic localisation. Three consecutive exceedances trigger an alert at the third timestamp. A 24-hour cooldown limits repeats, including during persistent exceedances.

## Held-out results

| Detector | Alerts | Temporal matches | Precision | Recall | Median delay (h) | Median path error (m) | Matches within 300 m |
|---|---:|---:|---:|---:|---:|---:|---:|
| seasonal_median | 272 | 18/19 | 0.066 | 0.947 | 12.791666666666668 | 1198.906575 | 4/19 |
| lstm_autoencoder | 247 | 18/19 | 0.073 | 0.947 | 19.458333333333336 | 1388.861625 | 2/19 |

Temporal matches use maximum-cardinality one-to-one matching of alerts to **new 2019 leak onsets**, between onset and min(repair, onset+7 days). Ties favour shorter delay. Every unmatched alert is charged as false; every unmatched new onset is missed. Leaks carried over from 2018 are not new test events. An unmatched alert can reflect an old persistent leak; our conservative onset metric still charges it. A second evaluation requires network path distance to the leaking pipe midpoint <=300 m. Pipe lengths supply distance; pumps and valves remain graph connections with zero additional pipe length. This measures pipe-route distance, not travel time or hydraulic isolation distance. Local XY positions are not latitude/longitude. This is not the official competition economic score. Temporal matching alone can reward coincidental alerts; assess the spatial-constrained metric and false-alert count alongside it. Detection delay is conditional on detected leaks and cannot represent misses.

## Interpretation and limits

Retain both baseline and LSTM outcomes even when the baseline wins. There is no evidence of deployment-grade sensitivity or superiority from a single simulated network. No prospective field validation, independent utility holdout, official economic scoring or savings claim is made. Event matching windows and alert budgets are fixed engineering choices rather than an operating optimum. Persistent leaks, changing demands and high background pressure variability complicate unsupervised thresholding. The research implementation is reproducible; operational leak detection remains unvalidated.

## Reproduction and evidence

Run `python -m water_leaks.experiment` to verify source hashes, fit both models, and regenerate metrics, alert records and figures. `results/training.json` records the executed runtime and sample counts; `results/checksums.json` binds model and evidence files. `pytest -q` verifies causality, matching, API parity and input rejection. `python verify_deployment.py` verifies the running TimescaleDB/API/Grafana stack. Integration tests require the real TimescaleDB extension; ordinary PostgreSQL is not accepted as a substitute.

Source: Vrachimis et al., Dataset of BattLeDIM, https://doi.org/10.5281/zenodo.4017659 . Publisher README and configuration are retained with checksummed measurements.
