# 02. Water Distribution Network Leak & Pressure Anomaly Detector

Status: **specified; implementation pending**.

## Data contract

Water quality and river gauge data cannot supply labelled distribution-network leaks; preserve sensor topology and units.

Named source candidates (not all verified or integrated): BattLeDIM; UCI Water Treatment; USGS NWIS.

## Required evaluation

Hold out leak events and time blocks; event precision/recall, detection delay and spatial localisation error.

## Completion deliverables

LSTM autoencoder, TimescaleDB, FastAPI and spatial Grafana alerts.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
