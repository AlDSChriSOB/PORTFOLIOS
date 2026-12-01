# 12. Customer Churn Prediction with Causal Uplift Modeling

Status: **specified; implementation pending**.

## Data contract

Randomised conversion uplift is not churn uplift; Telco lacks randomised treatment labels. Do not invent RFM fields.

Named source candidates (not all verified or integrated): Criteo uplift; Hillstrom; Telco churn.

## Required evaluation

Separate churn and treatment-effect tasks; held-out AUUC/Qini with uncertainty and propensity-aware policy value.

## Completion deliverables

Churn risk model, uplift policy scoring and CRM webhook simulator.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
