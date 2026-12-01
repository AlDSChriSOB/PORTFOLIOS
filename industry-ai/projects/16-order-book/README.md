# 16. Limit Order Book Imbalance & Price Direction Engine

Status: **specified; implementation pending**.

## Data contract

Snapshots require sequence-aware reconstruction; microsecond inference must be measured on named hardware, excluding neither hidden work nor preprocessing.

Named source candidates (not all verified or integrated): FI-2010; LOBSTER samples; Binance/Coinbase.

## Required evaluation

Day-disjoint chronological splits; macro-F1, calibration, fee-aware paper simulation and latency percentiles.

## Completion deliverables

Order-flow features, LightGBM/PyTorch, ONNX and FastAPI.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
