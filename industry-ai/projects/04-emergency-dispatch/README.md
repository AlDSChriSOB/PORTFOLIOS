# 04. Emergency Response & Ambulance Dispatch Demand Forecaster

Status: **specified; implementation pending**.

## Data contract

Incident demand, dispatch and arrival times are distinct; suppress sensitive location details.

Named source candidates (not all verified or integrated): NYC EMS; Seattle Fire 911; London Datastore; NOAA.

## Required evaluation

Spatial/temporal holdouts; count deviance, forecast coverage; paired simulator seeds for response-time comparisons.

## Completion deliverables

H3 demand model, SimPy relocation experiments and Streamlit.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
