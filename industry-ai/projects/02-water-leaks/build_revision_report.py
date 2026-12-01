"""Build release evidence directly from executed, versioned result files."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg');matplotlib.rcParams['svg.hashsalt']='water-revision-v2'
import matplotlib.pyplot as plt
from water_leaks.data import ROOT

out=ROOT/'results/revision';metrics=json.loads((out/'metrics.json').read_text())
uncertainty=json.loads((out/'uncertainty.json').read_text());audit=json.loads((out/'field_data_audit.json').read_text())
diagnosis=json.loads((out/'false_alert_diagnosis.json').read_text());config=json.loads((ROOT/'models/revision.json').read_text())
rows=[]
for name,m in metrics.items():
    a,b=m['temporal_onset'],m['spatial_300m_onset']
    rows.append(f"| {name} | {a['alerts']} | {a['matched']}/{a['events']} | {a['event_precision']:.3f} | {a['false_alerts']} | {a['median_delay_hours']:.2f} | {a['median_path_error_m']:.1f} | {b['matched']}/{b['events']} |")
interval_rows=[]
for name,m in uncertainty.items():
    p,r=m['precision_95pct'],m['recall_95pct']
    interval_rows.append(f"| {name} | {p[0]:.3f}–{p[1]:.3f} | {r[0]:.3f}–{r[1]:.3f} |")
a=metrics['lstm_autoencoder']['temporal_onset'];b=metrics['topology_change_detector']['temporal_onset']
reduction=100*(a['false_alerts']-b['false_alerts'])/a['false_alerts']
report=f'''# Project 02 — completed software release and retrospective evidence

## Delivered application

The release contains publisher-verified ingestion with bounded retries, the original fitted PyTorch LSTM and seasonal baseline, a locked causal topology-aware revision, hourly ingestion, TimescaleDB storage, a durable operator queue, optimistic concurrency checks, decision audit/export, Grafana pressure/spatial panels, an interactive browser workspace, reproducible evidence and automated unit/integration/browser checks.

Open `/operations` on the running API. Load the clearly labelled historical demonstration, select a pressure-change candidate, acknowledge it, investigate, record a resolution or false-alarm decision, and export the log. The hourly ingestion endpoint rejects malformed or conflicting readings, reports warm-up instead of inventing a score, persists state between requests/restarts, suppresses duplicate retries, and mirrors configured telemetry to an actual Timescale hypertable. SQLite stores incident/workflow state in its own Docker volume. An optional operator key protects workflow access and changes; local ports bind to localhost.

A complete software demonstration is delivered. **Operational sensitivity, pipe localisation and prospective field reliability are not certified.** This project does not fabricate evidence to close that boundary.

## Original false-alert diagnosis

The initial alert policy emitted a new report every 24 hours during a sustained exceedance, even if the condition had never recovered. Of {diagnosis['lstm_autoencoder']['alerts']} original LSTM alerts, {diagnosis['lstm_autoencoder']['consecutive_same_sensor_daily_repeats']} consecutive same-sensor daily repeats were found. Seasonality, contaminated training data, pressure/flow operating changes and distribution drift remain relevant; hysteresis is not a guarantee that every remaining candidate is a leak.

## Locked revision

`V2_PROTOCOL.md` was written before the revised 2019 run. Estimate robust sensor noise on January–March 2018; select among 18 fixed candidates using April–June, July–September and October–December 2018. The objective is mean temporal F0.5 plus 0.1 times 300 m constrained recall, with fewer-alert/fixed-order ties. A development fold's matching opportunities end at its end boundary. The selected method is **{config['method']}**, threshold **{config['threshold']}**, persistence **{config['persistence_hours']} hours**. The stored configuration SHA256 is `{hashlib.sha256((ROOT/'models/revision.json').read_bytes()).hexdigest()}`. `selection.json` retains all development candidates and folds.

References use measurements 1–4 weeks earlier, at least three valid weekly values, and a preceding-week background with the latest twelve hours excluded. The six-hour median change is scaled by historical robust noise; peer contrast removes half the common pressure shift. Each sensor score combines its own change with its three closest pressure sensors, weighted by nominal network pipe-route distance. This is a topology-informed heuristic, not a calibrated hydraulic sensitivity inverse model. Recovery below half threshold for twelve hours is required to rearm. Same-area reports within 600 m and 72 hours are deduplicated. Gaps reset episode counters; warm-up and missing-data states cannot create confirmed incidents.

## 2019 retrospective comparison

The original 2019 results were already inspected before this revision was proposed. Consequently these comparisons are **retrospective development evidence**, not a fresh independent test. No configuration was selected using revised 2019 metrics. Source observations and original results are retained.

| Detector | Alerts | Temporal matches | Precision | Unmatched alerts | Median detected delay (h) | Median matched route error (m) | Matches within 300 m |
|---|---:|---:|---:|---:|---:|---:|---:|
'''+ '\n'.join(rows)+f'''

Compared with the original LSTM, unmatched alerts decrease by **{reduction:.1f}%** ({a['false_alerts']} to {b['false_alerts']}). Temporal matching still finds {b['matched']}/{b['events']} onsets. Spatial-constrained matches improve from 2 to 4, equalling the seasonal baseline. **Median detected delay worsens** from {a['median_delay_hours']:.2f} to {b['median_delay_hours']:.2f} hours, and the median route error for temporally matched alerts worsens. These adverse comparisons are part of the result. Temporal matching within seven days can reward coincidental alerts; the revised precision remains low and is not a deployment-grade operating claim. Misses have no finite delay, so conditional median delays do not describe all leaks.

Matching is one-to-one, after onset and before min(repair, onset+7 days). Persistent leaks carried from 2018 are not new 2019 onsets; unmatched responses to them still incur a false-alert charge. The spatial evaluation adds a <=300 m pipe-route criterion. Pumps/valves remain graph connections with zero additional pipe length; this is not travel time or hydraulic isolation distance. These are our transparent metrics, not the official competition economic score.

## Descriptive uncertainty

Calendar months are resampled 2,000 times with seed 42, retaining the original fixed event/alert matching assignments. Precision counts are clustered by alert month; recall counts by onset month. Alert identity includes timestamp and sensor, so another candidate raised at the same time does not inherit a match. The intervals below are conditional descriptive sensitivity summaries. Twelve months from one simulated network cannot establish independent utility generalisation or statistical superiority, and they do not account for retrospective method development or rematching under resampling.

| Detector | Precision 95% interval | Recall 95% interval |
|---|---:|---:|
'''+ '\n'.join(interval_rows)+f'''

## Real-data evidence audit

A new public utility-derived source was ingested and checksummed: Bábela, Munk and Munková, DOI https://doi.org/10.5281/zenodo.15096167 (CC BY 4.0); descriptor https://doi.org/10.1038/s41597-026-07203-5 . It supplies **{audit['rows']:,} rows, {audit['features']} precomputed anomaly-score features**, {audit['missing_values']:,} missing feature values ({100*audit['missing_fraction']:.1f}%) and {audit['positive_proximity_rows']:,} positive proximity rows. Its source row order is not chronological. Sorting produces {audit['contiguous_positive_runs_after_sort']} positive runs, which are not an exact leak count; overlapping proximity windows can merge events.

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
'''
(out/'REPORT.md').write_text(report)
names=list(metrics)
fig,axes=plt.subplots(1,3,figsize=(13,4))
for ax,key,label in zip(axes,['event_precision','false_alerts','median_delay_hours'],['Event precision','Unmatched alerts','Detected delay (h)']):
    values=[metrics[n]['temporal_onset'][key] for n in names]
    ax.bar(range(3),values,color=['#9ca3af','#2563eb','#0f9b8e']);ax.set_xticks(range(3),['Seasonal','LSTM','Revision']);ax.set_title(label)
fig.suptitle('Retrospective 2019 comparison — adverse trade-offs retained');fig.tight_layout()
fig.savefig(out/'comparison.svg',metadata={'Date':None});plt.close(fig)
files=[ROOT/'V2_PROTOCOL.md',ROOT/'models/revision.json']+list(out.glob('*'))
checks={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.is_file() and p.name!='checksums.json'}
(out/'checksums.json').write_text(json.dumps(checks,indent=2)+'\n')
print('Built revision report, figure and checksums.')
