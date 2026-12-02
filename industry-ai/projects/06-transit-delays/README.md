# Transit Service Control Desk

A workplace application for a transit service controller: monitor predicted timetable deviations and reported occupancy, inspect a trip, assign a review, record decisions and export an audited shift log. It uses actual MBTA GTFS-realtime feeds matched to the published static timetable.

![Transit control workspace](evidence/desktop.png)

[Verified deployment run](https://github.com/AlDSChriSOB/Transit-Service-Control-Desk/actions/runs/46811262559): 11 PostgreSQL tests, desktop/mobile browser workflow, exports and restart persistence passed. A separate actual provider-refresh integration receipt is in `evidence/live-refresh.json`. `VERIFICATION.json` identifies the tested application commit.

## Run

```bash
python configure.py
docker compose up --build -d --wait
```

Open http://localhost:8006, enter `APP_TOKEN` from the generated private `.env`, then load the attributed source snapshot or fetch current provider feeds. PostgreSQL retains snapshots and cases in `transit-db`; static-feed cache uses `transit-cache`. `docker compose down` preserves these volumes. Ports bind only to localhost; configure HTTPS and organisation access controls before wider exposure. The key is shared operator access, not individual identity verification.

Local Python / SQLite:

```bash
python -m pip install -r requirements.txt
python run.py
```

Set `APP_TOKEN` to require a key with the local command. SQLite state and the optional static cache are under `state/`. Protected endpoints use `X-Operator-Key`; API documentation is at `/docs`.

## A service-control shift

1. Load the supplied snapshot and check its timestamp and age. It is a recorded sample, not automatically live. The release contains 15,269 predicted stop events, 15,204 schedule matches and 324 vehicle reports; 211 report an occupancy status. There are 685 trips with predictions within three hours of the source timestamp. Missing occupancy is unknown, not empty.
2. Filter by route, review status or trip/stop search. Review candidates reflect at least five minutes of predicted lateness, reported crowding, or stale linked vehicle reports. Inspect the stop sequence, arrival/departure predictions, timetable deviations and any provider uncertainty. Cancelled trips without forecasts are listed separately.
3. Create a case for a trip with a planned controller, capacity, passenger-information or monitoring review. The case preserves its source snapshot and service date; later feed refreshes do not overwrite its original evidence.
4. Assign an owner, progress the review and resolve it with an outcome and note. Concurrent changes and duplicate active cases for the same service-day trip are rejected. Closed decisions are immutable; new follow-up work uses a new case.
5. Download the case list as CSV and a selected case with its complete audit as JSON. Recorded review actions do not control vehicles, change a timetable or send passenger notifications.

## Live ingestion

**Fetch current provider feeds** retrieves official trip updates, vehicle reports and the static schedule, then stores a new attributed snapshot. Static GTFS is cached for 24 hours. Failed refreshes preserve the previous database snapshot. Identical source hashes are idempotent. Snapshot age remains visible, including when provider data are old.

To enable periodic refresh in a running local deployment:

```bash
docker compose --profile live up -d collector
```

The optional worker refreshes every 120 seconds. It does not run in the default verification deployment. Stop it with `docker compose --profile live stop collector`. `collector.py --once` also supports one refresh with `APP_URL` and `APP_TOKEN` in the environment. Provider availability is required. The first refresh downloads about 20 MB of static GTFS; internal ZIP contents are larger.

`python ingest_source.py` creates a reproducible source extract. `--trips-file`, `--vehicles-file` and `--static-file` allow reproduction from official downloaded files. `data/provenance.json` records URLs, source hashes, timetable version, transformations and field counts; the derived snapshot hash protects the bundled sample.

## Source and interpretation

Data provided by **MassDOT and the Massachusetts Bay Transportation Authority (MBTA)** under the [MassDOT Developers License Agreement](https://github.com/mbta/gtfs-documentation/blob/master/developers-license-agreement.pdf). This independent application is not affiliated with or endorsed by either provider, uses no provider logos and claims no ownership of their data. The source agreement is included with the data. [Official GTFS-realtime documentation](https://github.com/mbta/gtfs-documentation/blob/master/reference/gtfs-realtime.md) describes the fields.

The importer matches trip ID, stop sequence and stop ID to the captured static timetable. Service-day times use GTFS noon-minus-twelve-hours semantics, including times beyond 24:00. Unmatched schedules remain unknown. Predicted timetable deviation is the provider event prediction minus the scheduled event; it is **not an observed arrival delay**. Downstream differences describe predicted lateness and do not establish causal delay propagation. Provider uncertainty is displayed in seconds without inventing a confidence percentage or coverage guarantee.

Reported occupancy statuses/percentages are used where present; no passenger counts or custom crowding forecasts are invented. Precise vehicle locations and driver identities are excluded from the extract. There is no trained custom delay/crowding model or retrospective forecast-accuracy claim from one snapshot. A separately observed historical arrival/occupancy archive would be needed to validate such models. Priority is an explicit operational review rule, not an automatic service-control decision.

## Verify

```bash
python -m pytest tests -q
```

Tests cover source integrity and counts, schedule arithmetic and daylight-saving semantics, unknown occupancy/uncertainty, route and future-event filters, case lifecycle and frozen evidence, duplicate/concurrent updates, outcomes, safe exports, persistence and preservation after a failed provider refresh. The GitHub workflow additionally deploys PostgreSQL, runs the suite against it, exercises real Chrome at desktop/mobile sizes, downloads exports and checks a resolved case after application restart. These checks use the frozen real sample; live refresh has a separate integration receipt when executed.

Manual deployment check: `APP_TOKEN=<configured-key> python verify_application.py`, then the same environment with `python verify_application.py --browser`. Browser checks require Playwright and Chrome and should use a disposable database. Individual identities, source retention limits, migrations, organisational intervention policies and independent service validation remain integration work before live operational reliance.
