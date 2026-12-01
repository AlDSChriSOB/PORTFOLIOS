# 19. Environmental & Industrial Bioacoustic Classifier

Status: **specified; implementation pending**.

## Data contract

Species, urban events and machine faults are distinct label spaces; recordings from one source must not cross splits.

Named source candidates (not all verified or integrated): Xeno-canto; BirdCLEF; UrbanSound8K; MIMII.

## Required evaluation

Recording/site-disjoint folds; macro-F1, PR-AUC and noise robustness with confidence intervals.

## Completion deliverables

Mel features, AST, SpecAugment, Gradio and Docker.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
