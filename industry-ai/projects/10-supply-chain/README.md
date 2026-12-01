# 10. Supply Chain Lead-Time Risk & OTIF Forecaster

Status: **specified; implementation pending**.

## Data contract

Remove post-shipment delay/status fields; late-delivery labels do not establish in-full performance.

Named source candidates (not all verified or integrated): DataCo; BTS freight; UN Comtrade; World Bank LPI.

## Required evaluation

Time and supplier holdouts; PR-AUC, Brier score, lead-time error and reorder service levels.

## Completion deliverables

DVC, XGBoost, PostgreSQL, FastAPI and automated alerts.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
