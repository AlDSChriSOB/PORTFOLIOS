# Waste Collection Route Manager

A workplace application for a municipal collection supervisor: review real bin-fill observations, prioritise collection, calculate feasible route orders, assign a reviewed run, record collected and missed stops, and export manifests and audited outcomes.

![Collection operations workspace](evidence/desktop.png)

[Verified deployment run](https://github.com/AlDSChriSOB/Waste-Collection-Route-Manager/actions/runs/46809353462): 10 PostgreSQL tests, desktop/mobile browser workflow, manifests/audit downloads and restart persistence passed. `VERIFICATION.json` identifies the tested application commit.

## Run

```bash
python configure.py
docker compose up --build -d --wait
```

Open http://localhost:8005. Enter `APP_TOKEN` from the generated private `.env`, then open the workspace. PostgreSQL retains plans and decisions in the `collection-db` volume. `docker compose down` preserves that volume. Ports bind to localhost; configure HTTPS and organisation access controls before wider exposure. The key is shared operator access, not individual identity verification.

Local Python / SQLite:

```bash
python -m pip install -r requirements.txt
python run.py
```

Set `APP_TOKEN` to require a key with the local command. SQLite state is under `state/`; the Docker deployment always requires a key. Protected API calls use `X-Operator-Key`. API documentation is at `/docs`.

## A complete collection shift

1. Inspect the monitoring list and bin history. Select observed collection candidates, or choose individual bins for a documented operational reason. ALERT and stale records stay in a separate review category. The reference date is 3 May 2021, not today.
2. Choose the start/end reference bin, available crews, maximum stops per crew, assumed service minutes per stop and shift duration. Calculate a feasible route order. All requested stops must be included once; infeasible requests are rejected instead of silently dropped.
3. Save a named draft with an owner and reason. Review road access/stopping restrictions, waste-stream segregation and sensor/readiness information, then confirm these checks to assign it.
4. Start the assigned run. Record each stop as collected or missed with a decision note. Complete the run after every stop has an outcome. Missed stops remain visible for follow-up; closed outcomes are immutable and follow-up work uses a new plan.
5. Download the assigned collection manifest and full audited report. State survives a restart. Software verification records are demonstration decisions, not evidence of actual field collections.

## Verified real observations

[Wyndham City Council, Smart Bin Daily Fill Level](https://data.gov.au/data/dataset/wyndham-smart-bin-fill-level-historical), Creative Commons Attribution 2.5 Australia. The official source contains 31,427 observations across 33 bin serial numbers from 26 June 2018 to 3 May 2021. Duplicate keys account for 768 extra rows. Two bin/date keys contain conflicting fill or threshold values; all records on those keys are excluded. The released extract contains **30,657 daily observations**. No fill values, emptying events, capacities or outcomes are invented.

The publisher fullness scale is **0–10**, observed in steps of two. It is retained without conversion to waste volume. Source thresholds are retained; NOT_READY is a collection-readiness value, not called a sensor outage. A recent reading at or above its threshold becomes a collection candidate; ALERT and readings older than three days require review. Gaps are not filled with zero. The next-report forecast is the median of up to seven preceding observed daily readings. A forward-only check on the final 30 days compares it with a last-reading baseline; emptying/compaction events are unlabelled, so this forecast supports review and does not override observed readiness.

`data/provenance.json` records the source, hashes, exclusions, exact counts and retrieval evidence. `python ingest_source.py` reproduces the extract. Use `--source-file <official-json-download>` when direct provider access is unavailable. The programme's source-audit workflow retrieved the original government resources without credentials. Provider updates require an explicit `--accept-source-update` after review; `--refresh-road-matrix` obtains a new attributed road matrix.

## Routing and capacity

OR-Tools solves a stop-count and shift-duration constrained vehicle-routing problem using a cached **real OSRM driving road-network matrix** for the 33 observed bin locations. Distances correspond to OSRM fastest routes, not globally shortest road distances. The solver is time limited; global optimality is not claimed. No straight-line fallback is used for missing road connections. The displayed sketch uses straight connectors to illustrate stop order and is explicitly not street geometry.

Road attribution: OSRM demonstration routing service, © OpenStreetMap contributors, ODbL. Retrieval time and source URL are saved in `data/road_matrix.json`. The largest snap distance in this release is approximately 29.4 m. There is no live traffic, truck height/weight restriction or surveyed stopping-access model. A selected reference bin is a planning origin, not a claimed real depot. Capacity is the entered maximum **stop count**, not measured truck volume or waste tonnage. Source descriptions do not establish every current waste-stream arrangement, so supervisor checks are required before assignment. This application does not physically dispatch vehicles.

## Verify

```bash
python -m pytest tests -q
```

The suite covers real source hashes/counts, duplicate/conflict exclusions, source readiness meanings, forward-only forecasts, exact-once route stops, road-matrix use, stop/time capacity, infeasible requests, authentication, assignment checks, collection/missed outcomes, concurrent updates, audited exports, safe CSV and persistence. The GitHub workflow additionally deploys PostgreSQL, runs the suite against it, exercises real Chrome at desktop/mobile sizes, downloads exports and verifies completed work after an application restart. Receipts and screenshots are workflow artifacts; local unit tests alone do not establish deployment success.

Manual deployment check: `APP_TOKEN=<configured-key> python verify_application.py`, then the same environment with `python verify_application.py --browser`. Browser checks require Playwright and Chrome and should use a disposable demonstration database. Provider-specific live ingestion, per-user identities, migrations and independent field validation remain deployment integration responsibilities.
