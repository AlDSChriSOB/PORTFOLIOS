# 13. Credit Default Risk & Expected Loss Scorecard

Status: **specified; implementation pending**.

## Data contract

PD alone cannot establish LGD or EAD; define outcome horizon, recovery fields and censoring.

Named source candidates (not all verified or integrated): Home Credit; LendingClub; Freddie Mac.

## Required evaluation

Out-of-time vintages; PR-AUC, calibration, Brier score, LGD error and expected-loss validation.

## Completion deliverables

Calibrated scoring API, drift monitoring and retraining workflow.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
