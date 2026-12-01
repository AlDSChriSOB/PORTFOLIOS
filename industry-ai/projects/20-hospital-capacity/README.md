# 20. Hospital Readmission & Bed Capacity Forecaster

Status: **specified; implementation pending**.

## Data contract

MIMIC-IV requires credentialing/training/DUA; public UCI offers an initial route. NHS aggregates cannot label patient readmissions.

Named source candidates (not all verified or integrated): MIMIC-IV; UCI Diabetes; NHS England A&E.

## Required evaluation

Patient-disjoint temporal validation; calibration, PR-AUC, subgroup uncertainty and queue occupancy/wait-time validation.

## Completion deliverables

Calibrated XGBoost, SHAP, SimPy, FastAPI and Streamlit.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
