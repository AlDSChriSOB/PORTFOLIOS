# Industry AI: 20 end-to-end projects

Owner: Christian Somtoo Obiechina. Programme opened 1 December 2026.

**All 20 projects are to be showcased in separate GitHub repositories. Projects 03–20 are workplace applications. Project 03 has passed PostgreSQL, browser and restart verification in its own repository; Project 04 has passed PostgreSQL, browser and restart verification in its own repository. Project 05 has also passed PostgreSQL, browser and restart checks. Project 06 has passed PostgreSQL, browser, restart and actual provider-refresh checks. Projects 07–20 remain to be implemented.**

This directory tracks the requested scope without substituting unrelated labels or fabricating data. Each project README defines the data contract, evaluation and deliverables. The JSON manifest is machine-readable. Do not confuse a passing smoke test or a source specification with full project completion.

| # | Project | Evidence status |
|---|---|---|
| 01 | [Regional Smart Grid Load & Renewable Generation Forecaster](projects/01-grid-load/README.md) | regional/weather benchmark and API evaluated; wider scope incomplete |
| 02 | [Water Distribution Network Leak & Pressure Anomaly Detector](projects/02-water-leaks/README.md) | application release implemented; revised detection and operator workflow; field reliability unproven |
| 03 | [Smart Meter Operations Manager](https://github.com/AlDSChriSOB/Smart-Meter-Operations-Manager) | verified application; 15 PostgreSQL tests, browser and restart passed |
| 04 | [Emergency Workload & Shift Planner](https://github.com/AlDSChriSOB/Emergency-Workload-Shift-Planner) | verified application; 11 PostgreSQL tests, browser and restart passed |
| 05 | [Waste Collection Route Manager](https://github.com/AlDSChriSOB/Waste-Collection-Route-Manager) | verified application; 10 PostgreSQL tests, browser and restart passed |
| 06 | [Transit Service Control Desk](https://github.com/AlDSChriSOB/Transit-Service-Control-Desk) | verified application; 11 PostgreSQL tests, browser, restart and live feed refresh passed |
| 07 | [Industrial Predictive Maintenance & RUL Engine](projects/07-predictive-maintenance/README.md) | specified; implementation pending |
| 08 | [Production Line Automated Visual Defect Detection](projects/08-visual-defects/README.md) | specified; implementation pending |
| 09 | [Manufacturing Yield Optimization & Golden-Batch Parameter Tuner](projects/09-manufacturing-yield/README.md) | specified; implementation pending |
| 10 | [Supply Chain Lead-Time Risk & OTIF Forecaster](projects/10-supply-chain/README.md) | specified; implementation pending |
| 11 | [Multi-Horizon Retail Demand & Inventory Replenishment](projects/11-retail-demand/README.md) | specified; implementation pending |
| 12 | [Customer Churn Prediction with Causal Uplift Modeling](projects/12-churn-uplift/README.md) | specified; implementation pending |
| 13 | [Credit Default Risk & Expected Loss Scorecard](projects/13-credit-risk/README.md) | specified; implementation pending |
| 14 | [Real-Time Transaction Fraud Detection](projects/14-fraud-streaming/README.md) | specified; implementation pending |
| 15 | [Multi-Asset Volatility Forecasting & VaR Monitor](projects/15-volatility-var/README.md) | specified; implementation pending |
| 16 | [Limit Order Book Imbalance & Price Direction Engine](projects/16-order-book/README.md) | specified; implementation pending |
| 17 | [Hybrid RAG & Citation-Grounded Technical Assistant](projects/17-regulatory-rag/README.md) | specified; implementation pending |
| 18 | [Contract, Invoice & Regulatory Filing Extractor](projects/18-document-extraction/README.md) | specified; implementation pending |
| 19 | [Environmental & Industrial Bioacoustic Classifier](projects/19-bioacoustics/README.md) | specified; implementation pending |
| 20 | [Hospital Readmission & Bed Capacity Forecaster](projects/20-hospital-capacity/README.md) | specified; implementation pending |

## Run and verify

`python -m pip install -r industry-ai/requirements.txt`

`python industry-ai/projects/01-grid-load/pipeline.py --offline`

`python -m unittest discover -s industry-ai/tests`

## Completion gate

For every project: verify provider access and licence, implement ingestion with retries/schema checks/checksums, implement the operator workflow with persistent decisions, assignments, audit and exports; validate any predictive component without future leakage; report failure modes, test an API/app, run deployment/reproduction checks, and publish results generated from the actual run. Record measured hardware for performance claims. Credentials stay in environment secrets; restricted data stay outside public Git. Simulation and augmentation must be labelled explicitly.

## Next work

Finish Project 01: longer history and rolling origins; subnational UK targets; electricity publication/revision ledger; prospective validation; public hosting; dispatch constraints and sensitivity analysis. Weather, Germany/France load and wind/solar targets, LightGBM/TFT comparison, DuckDB and a tested local forecast service are implemented in `projects/01-grid-load/advanced/`. Project 02 includes a complete application implementation, retrospective comparisons and an audited operator workflow. Field reliability is unproven. Project 03 is verified in its own repository. Project 04 is verified in its own repository. Implement Projects 07–20 as workplace applications against their individual acceptance criteria. Extract Projects 01–02 into independent repositories as well; their existing implementations remain in this programme repository until that is verified.

## Project 01 research release

[Case study](projects/01-grid-load/advanced/CASE_STUDY.md): annual inputs, seven rolling folds, constrained dispatch, deployed demo and validated model serving are delivered. The full original specification is not claimed complete: UK subnational measured demand and prospective production validation remain unresolved.
