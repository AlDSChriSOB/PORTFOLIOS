# 02. Water Distribution Network Leak & Pressure Anomaly Detector — application release

Implemented application with hourly ingestion, a topology-aware change detector, durable inspection queue, status/version checks, decision audit/export, TimescaleDB telemetry and Grafana spatial triage. The original fitted LSTM and seasonal baseline remain available for comparison. **Operational leak detection remains unvalidated.** Stack verification results are recorded by the dedicated GitHub Actions workflow, not inferred from configuration files.

[Release report and revised comparison](results/revision/REPORT.md) · [Original executed report](results/REPORT.md) · [Interactive summary](dashboard.html) · [Metrics](results/metrics.json) · [Workflow](../../../.github/workflows/water-leaks.yml)

## Use the completed application

Start the Docker stack as described below and open **http://127.0.0.1:8000/operations**. Load the labelled historical demonstration, select a candidate, acknowledge/investigate it, record a resolution or false-alarm decision, and export the audited log. Repeated replay does not duplicate incidents or reset decisions. `/operations/ingest` accepts an ordered hourly observation; `/v2/model` documents its schema. Warm-up is reported explicitly. Observations must arrive chronologically; identical retries are idempotent and conflicting timestamps are rejected. Each source has separate state. New telemetry is mirrored to `live_measurements` when TimescaleDB is configured.

Workflow state persists in the `water-ops` Docker volume. Set optional `OPERATOR_TOKEN` in `.env` to protect operator reads and changes; enter that value in the workspace's operator-key field. An empty token permits local demonstration access on the localhost-bound ports. Scores are anomaly scores, not calibrated probabilities or confirmed leaks. The stored schema is specific to the benchmark network; another utility requires its own calibration and verified schema.

The v2 selection uses 2018 only; 2019 comparisons are retrospective because those results were inspected previously. Unmatched alerts decrease from 229 to 135; detection delay becomes worse. See the full report, uncertainty and independent-data audit rather than treating the change as a universal accuracy claim.

## Data and what the results mean

BattLeDIM is a **publisher-simulated hydraulic benchmark**, not real utility field measurements. We use the original published data, without generating extra observations or fake leak labels. Its use here is a benchmark implementation of the specified source, not fulfilment of a real-data field-validation requirement. Source DOI: https://doi.org/10.5281/zenodo.4017659 , Vrachimis et al., CC BY 4.0. Attribution, original README/configuration, publisher MD5 and captured SHA256 are included in `data/`. Compressed snapshots decompress to exact source bytes. No access credentials are required.

Real **UCI Water Treatment Plant** data (https://doi.org/10.24432/C5W03G) are independently ingested and audited: 527 daily observations, 38 numeric measurements. The unlabelled anomaly baseline uses chronological training medians for missing values. Do not interpret its flags as leak detections. The **USGS continuous river-discharge API** is a separate context adapter; river gauges do not establish pipe leaks. Its units and quality flags remain in the source snapshot. No joining of unrelated plant, river and distribution-network timestamps or outcomes is performed.

Training: Jan–Sep 2018, contaminated unsupervised data. Calibration: Oct–Dec 2018, fixed 99.5% threshold without labels. Test: 2019 new leak events only. No test-period refitting/tuning. Three consecutive hourly exceedances and 24-hour cooldown; one-to-one onset matching within seven days, with a separate <=300 m network-distance criterion. These metrics are not the official competition economic score. Read the report for false-alert burden, carry-over leaks, conditional delay and spatial limitations.

## Reproduce locally

Python 3.12. Use a virtual environment. Install CPU PyTorch first to avoid unnecessary CUDA dependencies:

```bash
pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
python -m water_leaks.experiment
python -m water_leaks.context_sources
python -m water_leaks.revision
python -m water_leaks.field_audit
python build_revision_report.py
python verify_revision.py
python build_dashboard.py
python -m pytest -q
uvicorn water_leaks.api:app --host 127.0.0.1 --port 8000
```

`http://127.0.0.1:8000/operations` serves the operator workspace; `/` preserves the original interactive summary; `/docs` provides the API schema. Offline reproduction uses included verified snapshots. To refresh the publisher snapshots, run `python -m water_leaks.experiment --ingest`. Source changes fail publisher MD5 checks, rather than silently changing the benchmark. `python -m water_leaks.context_sources --fetch --usgs` refreshes the real-context sources separately; network failures propagate and cannot substitute fabricated data.

```bash
curl -H 'Content-Type: application/json' --data-binary @results/request.json http://127.0.0.1:8000/score
```

The API accepts exactly 24 consecutive hour-end observations with 37 ordered sensors; `/model` specifies identifiers, units and cutoffs. Rejects nonfinite/ragged values, missing/reordered sensors, gaps and unsupported timestamps. The publisher's benchmark timezone is unspecified, so requests use its naive source clock. `/score` is stateless; it reports threshold exceedance, not confirmed leaks or persisted alerts. Replay uses the persistence/cooldown policy. `/replay` reads frozen benchmark alerts; `/alerts` requires TimescaleDB and fails explicitly if unavailable.

## TimescaleDB, API and Grafana

Create a local `.env` file (excluded from git) with `WATER_DB_PASSWORD` and `GRAFANA_ADMIN_PASSWORD`. Use URL-safe passwords for the example connection string. Ports bind only to localhost. The stack is a local research deployment and has no public-service authentication layer.

```bash
docker compose up --build -d --wait
docker compose exec api python -m water_leaks.db
```

Grafana: `http://127.0.0.1:3000/d/water-leaks`, username `admin`, password from `.env`. Provisioning includes pressure time series, unconfirmed alerts and a spatial XY plot in network metres. Local network coordinates must not be used as latitude/longitude. Dashboard time defaults to 2019; UTC display is only a visual convention for the timezone-unspecified benchmark clock.

For a complete integration check, export the same local passwords and set `DATABASE_URL=postgresql://water:YOUR_PASSWORD@127.0.0.1:5432/water`, then run:

```bash
python verify_deployment.py
```

It loads the entire hourly panel twice, checks idempotency and numeric round-trip, confirms both **real Timescale hypertables**, exercises actual HTTP scoring/validation/database alert routes, and queries the Grafana PostgreSQL datasource. It fails if the extension or datasource is absent. The CI workflow builds the API container and executes this full stack, uploading a receipt and test results as an artifact. Service image digests are pinned.

`docker compose down` stops services and preserves the database volume. Do not run `down -v` if you want to retain it.

## Scope and remaining evidence

The software demonstrates replay and research evaluation. It does not establish robust pipe localisation, acceptable operational precision, real utility performance or water savings. Real network pressure/flow histories, topology and verified maintenance/leak records are needed for independent field validation. The temporal and spatial scores must be considered together; frequent alerts can produce coincidental temporal matches. Fitted artifacts, raw provenance, prediction scores, evaluation matching records, figures, source code and meaningful interface/evaluation tests are included.
