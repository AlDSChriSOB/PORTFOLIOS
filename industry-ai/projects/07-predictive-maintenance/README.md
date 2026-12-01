# 07. Industrial Predictive Maintenance & RUL Engine

Status: **specified; implementation pending**.

## Data contract

Distinguish real fleets from simulated C-MAPSS and synthetic Azure records; avoid future maintenance leakage.

Named source candidates (not all verified or integrated): SCANIA Component X; NASA C-MAPSS; Azure predictive maintenance.

## Required evaluation

Engine/fleet-disjoint splits; censoring-aware survival metrics, RUL MAE and interval coverage.

## Completion deliverables

Signal features, CNN/survival models, InfluxDB and maintenance tickets.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
