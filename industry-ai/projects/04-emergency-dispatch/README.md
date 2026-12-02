# Emergency Workload & Shift Planner

A workplace planning application for a service operations manager: inspect real dispatch workload, forecast demand by coarse zone, enter shift assumptions, allocate a crew budget, save a draft, record review and approval, and export a staffing manifest with its audit history.

![Shift planning workspace](evidence/desktop.png)

[Verified deployment run](https://github.com/AlDSChriSOB/Emergency-Workload-Shift-Planner/actions/runs/46807375773): 11 PostgreSQL tests, desktop/mobile browser workflow, manifest/report downloads and restart persistence passed. `VERIFICATION.json` identifies the tested application commit.

## Run

```bash
python configure.py
docker compose up --build -d --wait
```

Open http://localhost:8004. Enter `APP_TOKEN` from the generated private `.env`, then open the workspace. PostgreSQL data is retained in the `planner-db` volume. `docker compose down` preserves it. Ports bind only to localhost. Configure HTTPS and organisation access controls before wider exposure.

For a local SQLite demonstration:

```bash
python -m pip install -r requirements.txt
python run.py
```

Set `APP_TOKEN` to require an operator key with the local command. SQLite state is under `state/`. The Docker deployment requires a key. Protected API calls use `X-Operator-Key`; interactive API documentation is at `/docs`.

## Run a planning shift

1. Open the observed demand dashboard and inspect the daily history. The source contains 29,373 Seattle Fire Department dispatch calls across 92 historical days and 24 coarse planning groups, including an unlocated group.
2. Select a forecast date with sufficient prior history. The default is 1 October 2025, immediately after the bundled data coverage. Run the forecast check to compare weekday/hour averages with a last-week baseline using only preceding observations.
3. Enter shift start, duration, available crews, assumed service minutes per call and target utilization. Calculate the suggested allocation, edit zone crew counts and recalculate. The server rejects allocations above the available budget and preserves unallocated capacity explicitly.
4. Save a named draft with an owner and decision note. Submit it for review, then approve or return it to draft. Changes to allocations under review must return to draft. Final approvals and cancellations are immutable; revised work requires a new plan.
5. Download the approved staffing manifest and full plan/audit JSON. The saved record retains the exact forecast, allocations and assumptions. It survives an application restart.

The planner does not send messages, dispatch vehicles or alter a real staffing roster. Review is a recorded workflow decision using a shared operator key; it is not independent identity verification or enforced separation of duties.

## Observations, forecast and scenario

[City of Seattle / Seattle Fire Department, Seattle Real Time Fire 911 Calls](https://data.seattle.gov/Public-Safety/Seattle-Real-Time-Fire-911-Calls/kzjm-xkqj), Public Domain. July–September 2025 call times are interpreted in America/Los_Angeles and aggregated by hour and H3 resolution-6 zone. Addresses, incident identifiers, response types and precise coordinates are excluded from the committed extract. Thirty-six calls with missing/out-of-area coordinates remain in the unlocated group. No incident counts are invented. Provenance, hashes, transformation and coverage are recorded in `data/provenance.json`. `python ingest_source.py` refreshes this historical extract from the official API; source corrections may change the receipt and should be reviewed before replacing a released sample.

Forecasts use up to eight preceding weeks of weekday/hour counts, with zero-count hours retained. Per-zone bands use the 90th percentile of absolute errors from forward-origin predictions on the previous 14 days. These are empirical review bands, not guaranteed coverage. The operational check compares mean absolute errors against last week's count for the same hour and zone. Neither result establishes staffing effectiveness.

Capacity is an explicit approximation: expected calls multiplied by assumed service minutes versus entered crew-hours at the chosen utilization target. Suggested whole-crew allocations use proportional largest remainders with deterministic ties. Zones cannot borrow capacity. Travel, service-duration variability, medical severity, skill mix, simultaneous incidents, queue waits and vehicle availability are not modelled. Forecast sums of marginal bounds are labelled as such, not calibrated shift intervals. Missing telemetry hours cannot be distinguished from zero activity in this source. This historical fire-dispatch dataset is not ambulance-only demand and supplies no observed response times.

## Verify

```bash
python -m pytest tests -q
```

Tests check source integrity/counts/privacy, authentication, forward-only forecasts and zero hours, baseline comparison, crew-budget arithmetic, invalid assumptions, draft/review/approval transitions, optimistic concurrency, final-decision immutability, audited exports and persistence. The GitHub workflow additionally deploys PostgreSQL, runs the suite against it, uses a real Chrome browser at desktop/mobile sizes, downloads the manifest/report and checks that approval persists through an application restart. Receipts and screenshots are workflow artifacts. Unit tests alone do not establish deployment success.

Manual deployment check: `APP_TOKEN=<configured-key> python verify_application.py`, then `python verify_application.py --browser` with the same environment. Browser checks require Playwright and Chrome and should use a disposable demonstration database. Individual identities, migrations, service telemetry and independent operational validation are integration work before any live use.
