# 09. Manufacturing Yield Optimization & Golden-Batch Parameter Tuner

Status: **specified; implementation pending**.

## Data contract

Observational feature importance does not identify causal setpoint changes; constrain recommendations to observed feasible support.

Named source candidates (not all verified or integrated): UCI SECOM; continuous-flow manufacturing; Tennessee Eastman.

## Required evaluation

Temporal batch holdout; PR-AUC, yield calibration and simulator-validated constraints.

## Completion deliverables

LightGBM, Optuna/BoTorch, SHAP and setpoint dashboard.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
