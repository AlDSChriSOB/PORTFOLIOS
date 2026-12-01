# 08. Production Line Automated Visual Defect Detection

Status: **specified; implementation pending**.

## Data contract

Category-level image labels and pixel masks are different supervision; disclose augmentation as synthetic.

Named source candidates (not all verified or integrated): MVTec AD; NEU; Severstal.

## Required evaluation

Product-disjoint evaluation; pixel/image AUROC, localisation metrics and measured device-specific FP32/INT8 latency.

## Completion deliverables

YOLO, augmentation, ONNX/TensorRT benchmark and inspection UI.

Completion requires executed ingestion provenance, a reproducible training/evaluation run, baseline comparison, generated metrics/figures, tested interface, deployment instructions and documented limitations. A specification alone is not a completed project.
