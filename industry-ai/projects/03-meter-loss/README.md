# 03. Smart Meter Monitoring & Inspection Manager

Delivery style: **practical application and business workflow; no research manuscript or novelty claim**. Status: product scope agreed; implementation follows Project 02.

## Intended user outcome

An energy analyst imports verified meter-consumption records, sees data-quality issues and unusual consumption patterns, reviews meter history, creates a prioritised inspection order, assigns an owner, records the inspection outcome and exports a management report.

## Application deliverables

- Validated CSV import and scheduled/provider ingestion with source attribution, units and meter identifiers.
- Operational overview of consumption, missing/flat readings and unusual changes, with meter/date filters.
- Ranked inspection queue with clear reasons, meter history and configurable inspection capacity.
- Persistent inspection assignments, status changes, notes and an audit log.
- Exportable inspection lists and business reports, documented API, Docker deployment and user guide.
- Meaningful import, workflow, scoring, persistence and browser tests, including a clean deployment check.

## Data and decisions

Use genuinely available, licensed consumption data. London household or Irish CER consumption can support monitoring and anomaly triage; they do not prove theft. SGCC supervised labels can support a separate classifier only if access, licence and outcome meaning are verified. No synthetic consumption, invented theft labels or unearned accuracy claims. Until verified labels exist, label the product output as an **inspection candidate**, not an accusation or confirmed loss.

## Implementation direction

Python/Polars ingestion, PostgreSQL persistence, FastAPI and a usable web interface. Use a model only where it improves the operational workflow. XGBoost/SHAP can support an appropriately labelled classifier; experiment tracking stays behind the application interface. Software validation, trustworthy data and user tasks are required, but academic papers, literature reviews, hypotheses and publication-style experiments are not deliverables.

## Completion check

A user can import the supplied real dataset, identify an actionable meter issue, create and complete an inspection order, export the results, restart without losing state and deploy from the documented instructions. Screenshots, tests and deployment results demonstrate those tasks.
