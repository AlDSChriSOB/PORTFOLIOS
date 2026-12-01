# 06. Public Transit Delay Propagation & Passenger Crowding Predictor

Status: **specified; implementation pending**.

## Data contract

Vehicle location and trip updates do not necessarily contain passenger counts; crowding requires occupancy observations.

Named source candidates (not all verified or integrated): Mobility Database GTFS-RT; gtfsrt.io; TfL.

## Required evaluation

Forward service-day splits; delay MAE, propagation PR-AUC and arrival interval coverage.

## Completion deliverables

Kafka ingestion, CatBoost, Redis and arrival-confidence API.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
