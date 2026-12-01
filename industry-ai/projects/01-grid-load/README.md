# 01. Regional Smart Grid Load & Renewable Generation Forecaster

Status: **baseline evaluated; full scope incomplete**.

## Data contract

Load MW and renewable MW are separate targets; carbon intensity is not load. Weather must use forecasts available at issuance.

Named source candidates (not all verified or integrated): ENTSO-E; EIA; NESO; Open-Meteo.

## Required evaluation

Rolling chronological origins, seasonal naive, LightGBM and TFT; pinball loss, coverage, interval width and reserve shortfall.

## Completion deliverables

Automated ingestion, DuckDB, forecast API, reserve simulator.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.

## Executed baseline

Run `python pipeline.py` to ingest the latest Elexon GB national demand window. Run `python pipeline.py --offline` to reproduce the committed snapshot. See `results/metrics.json`, `results/provenance.json` and `results/predictions.csv`. The snapshot has a checksum and UTC retrieval time. Requires Python 3.11+, NumPy, pandas and scikit-learn.

The 24-hour benchmark uses publication-checked historical lags and calendar features, purged chronological training/calibration/test partitions, three gradient-boosting quantile models and split conformal interval adjustment. The dispatch study assumes reserve cost 1 and shortage cost 10 per MWh. It is a stylised study, not demonstrated real-world savings.

Elexon documentation: https://developer.data.elexon.co.uk/ ; source: https://data.elexon.co.uk/bmrs/api/v1/demand/outturn?format=json . Contains BMRS data © Elexon Limited copyright and database right 2026. Data remain governed by provider terms, not any code licence.

## Weather, regional and renewable extension

The [advanced implementation](advanced/README.md) now includes an executed Germany/France load and wind/solar benchmark with archived 48-hour-lead weather, LightGBM weather ablation, a trained Temporal Fusion Transformer, calibrated intervals and a tested FastAPI inference service. See the [generated comparison report](advanced/results/REPORT.md). Country-level grids are distinct from subnational UK regions. The original full project remains incomplete pending broader validation and operational dispatch/deployment work.

## Delivered research release

The [case study](advanced/CASE_STUDY.md) now reports annual inputs, rolling evaluations, uncertainty, constrained dispatch sensitivity, deployed scoring and its limitations. [Open the owner-private demonstration](https://christian-grid-intelligence.fastcocoa39.chatgpt.site). The broader UK subnational and production-operating requirements are still unresolved.
