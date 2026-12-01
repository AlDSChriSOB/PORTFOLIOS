# 05. Municipal Waste Collection Route & Fill-Level Optimizer

Status: **specified; implementation pending**.

## Data contract

Monthly tonnage cannot label individual bin fill levels; road routing requires vehicle/access constraints.

Named source candidates (not all verified or integrated): Smartbin telemetry; NYC DSNY; Melbourne; OpenStreetMap/OSRM.

## Required evaluation

Hold out bins and dates; fill MAE, overflow rate, distance and capacity violations against fixed routes.

## Completion deliverables

Fill predictor, OR-Tools VRP, FastAPI, Folium and dispatch manifests.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
