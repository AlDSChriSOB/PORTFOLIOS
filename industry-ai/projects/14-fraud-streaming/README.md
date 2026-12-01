# 14. Real-Time Transaction Fraud Detection

Status: **specified; implementation pending**.

## Data contract

PaySim is synthetic; graph/time leakage and delayed fraud labels require explicit controls.

Named source candidates (not all verified or integrated): IEEE-CIS; PaySim; Elliptic.

## Required evaluation

Forward event-time splits; precision at review budget, PR-AUC, throughput and p95/p99 latency.

## Completion deliverables

Kafka replay, stateful aggregation, scoring and Grafana.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
