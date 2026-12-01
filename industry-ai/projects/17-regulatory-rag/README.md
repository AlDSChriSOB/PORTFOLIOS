# 17. Hybrid RAG & Citation-Grounded Technical Assistant

Status: **specified; implementation pending**.

## Data contract

Respect EDGAR identity/rate requirements; version regulations; evaluate citations against retrieved passages.

Named source candidates (not all verified or integrated): SEC EDGAR; legislation.gov.uk; Ofgem/EPA.

## Required evaluation

Frozen question set; retrieval recall, grounded answer/citation accuracy, abstention and RAGAS with judge/version disclosure.

## Completion deliverables

Hybrid retrieval, reranker, Qdrant/pgvector and CI evaluation.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
