# 03. Smart Meter Non-Technical Loss & Meter Fault Classifier

Status: **specified; implementation pending**.

## Data contract

Consumption does not establish theft; London/CER data do not automatically provide theft labels. Access and reuse terms need verification.

Named source candidates (not all verified or integrated): SGCC; London household meters; Irish CER.

## Required evaluation

Customer-disjoint and chronological evaluation; PR-AUC, calibration and precision at inspection budget.

## Completion deliverables

Polars feature extraction, XGBoost, SHAP, MLflow and ranked inspection orders.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
