# 15. Multi-Asset Volatility Forecasting & VaR Monitor

Status: **specified; implementation pending**.

## Data contract

Handle adjusted prices, trading calendars, corporate actions, macro release vintages and provider terms.

Named source candidates (not all verified or integrated): Yahoo Finance; FRED; Alpha Vantage/Polygon.

## Required evaluation

Rolling GARCH vs sequence models; QLIKE, quantile loss, VaR exceedance and independence tests.

## Completion deliverables

Scheduled ingestion, DuckDB, stress tests and Streamlit.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
