# Project 02 — completed software release and retrospective evidence

## Delivered application

The release contains publisher-verified ingestion with bounded retries, the original fitted PyTorch LSTM and seasonal baseline, a locked causal topology-aware revision, hourly ingestion, TimescaleDB storage, a durable operator queue, optimistic concurrency checks, decision audit/export, Grafana pressure/spatial panels, an interactive browser workspace, reproducible evidence and automated unit/integration/browser checks.

Open `/operations` on the running API. Load the clearly labelled historical demonstration, select a pressure-change candidate, acknowledge it, investigate, record a resolution or false-alarm decision, and export the log. The hourly ingestion endpoint rejects malformed or conflicting readings, reports warm-up instead of inventing a score, persists state between requests/restarts, suppresses duplicate retries, and mirrors configured telemetry to an actual Timescale hypertable. SQLite stores incident/workflow state in its own Docker volume. An optional operator key protects workflow access and changes; local ports bind to localhost.

A complete software demonstration is delivered. **Operational sensitivity, pipe localisation and prospective field reliability are not certified.** This project does not fabricate evidence to close that boundary.

## Original false-alert diagnosis

The initial alert policy emitted a new report every 24 hours during a sustained exceedance, even if the condition had never recovered. Of 247 original LSTM alerts, 89 consecutive same-sensor daily repeats were found. Seasonality, contaminated training data, pressure/flow operating changes and distribution drift remain relevant; hysteresis is not a guarantee that every remaining candidate is a leak.

## Locked revision

`V2_PROTOCOL.md` was written before the revised 2019 run. Estimate robust sensor noise on January–March 2018; select among 18 fixed candidates using April–June, July–September and October–December 2018. The objective is mean temporal F0.5 plus 0.1 times 300 m constrained recall, with fewer-alert/fixed-order ties. A development fold's matching opportunities end at its end boundary. The selected method is **peer_contrast**, threshold **3.0**, persistence **6 hours**. The stored configuration SHA256 is `f02836d064e4b5b1af84a4ab2b681c3dcdd99d72235b7b08b4cda0aadd112adc`. `selection.json` retains all development candidates and folds.

References use measurements 1–4 weeks earlier, at least three valid weekly values, and a preceding-week background with the latest twelve hours excluded. The six-hour median change is scaled by historical robust noise; peer contrast removes half the common pressure shift. Each sensor score combines its own change with its three closest pressure sensors, weighted by nominal network pipe-route distance. This is a topology-informed heuristic, not a calibrated hydraulic sensitivity inverse model. Recovery below half threshold for twelve hours is required to rearm. Same-area reports within 600 m and 72 hours are deduplicated. Gaps reset episode counters; warm-up and missing-data states cannot create confirmed incidents.

## 2019 retrospective comparison

The original 2019 results were already inspected before this revision was proposed. Consequently these comparisons are **retrospective development evidence**, not a fresh independent test. No configuration was selected using revised 2019 metrics. Source observations and original results are retained.

| Detector | Alerts | Temporal matches | Precision | Unmatched alerts | Median detected delay (h) | Median matched route error (m) | Matches within 300 m |
|---|---:|---:|---:|---:|---:|---:|---:|
| seasonal_median | 272 | 18/19 | 0.066 | 254 | 12.79 | 1198.9 | 4/19 |
| lstm_autoencoder | 247 | 18/19 | 0.073 | 229 | 19.46 | 1388.9 | 2/19 |
| topology_change_detector | 153 | 18/19 | 0.118 | 135 | 54.46 | 1555.1 | 4/19 |

Compared with the original LSTM, unmatched alerts decrease by **41.0%** (229 to 135). Temporal matching still finds 18/19 onsets. Spatial-constrained matches improve from 2 to 4, equalling the seasonal baseline. **Median detected delay worsens** from 19.46 to 54.46 hours, and the median route error for temporally matched alerts worsens. These adverse comparisons are part of the result. Temporal matching within seven days can reward coincidental alerts; the revised precision remains low and is not a deployment-grade operating claim. Misses have no finite delay, so conditional median delays do not describe all leaks.

Matching is one-to-one, after onset and before min(repair, onset+7 days). Persistent leaks carried from 2018 are not new 2019 onsets; unmatched responses to them still incur a false-alert charge. The spatial evaluation adds a <=300 m pipe-route criterion. Pumps/valves remain graph connections with zero additional pipe length; this is not travel time or hydraulic isolation distance. These are our transparent metrics, not the official competition economic score.

## Descriptive uncertainty

Calendar months are resampled 2,000 times with seed 42, retaining the original fixed event/alert matching assignments. Precision counts are clustered by alert month; recall counts by onset month. Alert identity includes timestamp and sensor, so another candidate raised at the same time does not inherit a match. The intervals below are conditional descriptive sensitivity summaries. Twelve months from one simulated network cannot establish independent utility generalisation or statistical superiority, and they do not account for retrospective method development or rematching under resampling.

| Detector | Precision 95% interval | Recall 95% interval |
|---|---:|---:|
| seasonal_median | 0.045–0.093 | 0.824–1.000 |
| lstm_autoencoder | 0.048–0.106 | 0.833–1.000 |
| topology_change_detector | 0.088–0.155 | 0.857–1.000 |

## Real-data evidence audit

A new public utility-derived source was ingested and checksummed: Bábela, Munk and Munková, DOI https://doi.org/10.5281/zenodo.15096167 (CC BY 4.0); descriptor https://doi.org/10.1038/s41597-026-07203-5 . It supplies **8,737 rows, 18 precomputed anomaly-score features**, 16,804 missing feature values (10.7%) and 6,432 positive proximity rows. Its source row order is not chronological. Sorting produces 34 positive runs, which are not an exact leak count; overlapping proximity windows can merge events.

The publisher selected features using their association with the leak label across the dataset. Features are transformed anomaly scores, not the raw 37-pressure/flow/level schema expected by this model. The target means within **±7 days** of a reported leak; it is neither a precise onset nor an exclusively future outcome. The public release does not supply the network topology and exact event/repair locations required for independent spatial validation. Treating a downstream holdout of this release as independent validation would conceal upstream selection and label-construction limitations. No raw-pressure field performance, prospective warning accuracy or location accuracy is claimed from it. `field_data_audit.json` records the detailed checks. Real UCI treatment-plant and USGS river observations remain separate context tasks, not leak ground truth.

## Verification and reproduction

From the project directory, install the pinned dependencies as in README, then run:

```bash
python -m water_leaks.revision
python -m water_leaks.field_audit
python build_revision_report.py
python -m pytest -q
docker compose up --build -d --wait
python verify_deployment.py
python verify_browser.py
```

The original model does not need retraining for the revision. `python -m water_leaks.experiment` reproduces the archived original comparison. Source snapshots are available offline. Refreshes require publisher hashes to match. CI checks actual TimescaleDB/API/Grafana services and browser actions, saving receipts, JUnit results, exported decisions and desktop/mobile screenshots. Operator state is outside git. The Docker volumes preserve telemetry and decisions between service restarts; `down -v` intentionally deletes local volumes.

## Completion and remaining validity limits

The runnable application, data pipelines, model comparisons, operational workflow, deployment recipe and verification are the completed deliverable. No independent raw-pressure field dataset with usable event locations was available in the examined releases. High-precision reliable leak detection, causal pipe localisation, prospective multi-utility performance and financial/water savings therefore remain **unproven properties**, not silently claimed completion evidence. The software can be reviewed and demonstrated with that boundary clearly visible.
