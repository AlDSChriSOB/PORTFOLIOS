# Smart Meter Operations Manager

A workplace application for an energy analyst to review consumption, prioritise inspections, assign an owner, record findings and export an audited management report. Python, Polars, FastAPI and PostgreSQL; a responsive browser workspace is included.

![Meter operations workspace](evidence/desktop.png)

[Verified deployment run](https://github.com/AlDSChriSOB/Smart-Meter-Operations-Manager/actions/runs/46806445403): 15 PostgreSQL tests passed, desktop/mobile browser workflow and restart persistence passed. `VERIFICATION.json` identifies the tested application commit.

## Run the application

```bash
python configure.py
docker compose up --build -d --wait
```

Open http://localhost:8003. Copy `APP_TOKEN` from the generated `.env` into the operator-key field, then choose **Load real-data demonstration**. The generated credentials are private local configuration; never commit `.env`. PostgreSQL state is retained in the `meter-db` volume. `docker compose down` stops the application without deleting that volume. Deployment binds to localhost; configure HTTPS and your organisation's access controls before exposing it to a network.

For a local Python demonstration with SQLite:

```bash
python -m pip install -r requirements.txt
python run.py
```

The local Python command uses SQLite under `state/`. Set `APP_TOKEN` before starting it to require the operator key. The Docker deployment always requires a key. API documentation is at `/docs`; supply the `X-Operator-Key` header for protected endpoints.

## A complete shift workflow

1. Load the supplied real readings or import a CSV with `meter_id,timestamp,kwh`. Values are half-hour energy, not cumulative meter registers. Supply the provider and timezone. Explicit timestamp offsets avoid daylight-saving ambiguity.
2. Review the ranked list, consumption history and coverage. The sample's MAC000016 history ends at a publisher partition boundary. Its stale-feed flag prompts a request for complete source coverage; it does not establish a real outage.
3. Create an inspection, assign an owner and set a due date. Move assigned work to in progress, then complete it with an outcome and a decision note.
4. Export inspections as CSV and the audit report as JSON. Update the review thresholds and daily inspection capacity with a documented reason when shift priorities change.

Conflicting readings are rejected as one transaction. Identical duplicates and repeated imports are handled without double counting. The application prevents two active orders for one meter. Version checks prevent one operator from silently overwriting another operator's decision. Inspection history and rule changes remain auditable after a restart.

## Real data and interpretation

The bundled sample comes from [UK Power Networks / Greater London Authority, Low Carbon London](https://data.london.gov.uk/dataset/smartmeter-energy-consumption-data-in-london-households-vqm0d), published under Creative Commons Attribution. It contains 31,894 source rows for 12 anonymised meters in January–February 2013; 22 identical duplicates produce **31,872 unique readings**. No measurements or outcome labels were invented. No addresses or household demographics are bundled. This historical convenience sample is not a representative live fleet.

`data/provenance.json` records the publisher URL, exact ZIP member, source and derived hashes, transformations and limitations. `python ingest_source.py` reproduces the subset from the publisher's archive using HTTP range requests. Network availability is required for refresh; the application and checks work offline with the bundled sample.

Flags use explicit coverage, flat-reading and recent-versus-prior-week consumption rules, relative to the dataset's latest timestamp. They identify items for review, not theft or confirmed meter faults. Recorded outcomes are operator decisions, not independently validated labels. No savings, accuracy or field reliability claim is made from this demonstration. Imports are operator initiated; an authenticated provider feed is an integration task for a real deployment.

## Verification

```bash
PYTHONPATH=runtime python -m pytest tests -q
```

The suite covers the real-data hash and import, atomic rejection, duplicate handling, authentication, daylight-saving intervals, concurrent inspection creation, the full inspection lifecycle, optimistic concurrency, settings, safe CSV exports and persistence across clients. The verification workflow also runs these against a disposable PostgreSQL database, exercises the browser at desktop/mobile sizes, downloads exports and checks that completed work survives an application restart. Test receipts and screenshots are attached to the workflow run; a passing local unit suite alone does not prove deployment checks passed.

For manual deployment verification, set `APP_TOKEN` to the configured key and run `TEST_PROJECT_ROOT=. python verify_application.py`, then `TEST_PROJECT_ROOT=. python verify_application.py --browser`. Use a fresh disposable workspace for this scripted inspection scenario. Browser verification requires Playwright and Chrome. Production database migrations, individual user identities and provider-specific ingestion should be assessed before organisation-wide rollout.
