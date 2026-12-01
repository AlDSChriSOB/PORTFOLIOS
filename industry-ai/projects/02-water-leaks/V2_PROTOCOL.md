# Locked revision protocol — 1 December 2026

The 2019 BattLeDIM results have already been inspected. All further 2019 comparisons are retrospective development evidence, not an untouched test or independent field validation.

Before running revised detectors on 2019, use only 2018 to choose their configuration. Estimate sensor noise from January–March 2018. Use April–June, July–September and October–December as three chronological development blocks. Seasonal reference values use only observations 1–4 weeks earlier. Reject missing-hour contexts. Training is contaminated unsupervised history, not certified normal data.

The fixed candidate grid is three pressure-change methods (seasonal drop, peer contrast and flow-supported drop), standardised thresholds 2/3/4 and persistence 3/6 hours: 18 candidates. The pressure score combines each sensor with its three nearest neighbours by nominal pipe-route distance. Pressure-change baselines use the preceding week with the latest 12 hours excluded. Calibrate event episodes using hysteresis (12 hours below half threshold to rearm), and suppress same-area repeats within 600 m for 72 hours. The selection objective is the mean validation-block temporal F0.5 plus 0.1 times spatial-constrained recall; ties prefer fewer alerts, then the fixed candidate order. Save the chosen configuration and its SHA256 before evaluating 2019. Do not change parameters after that evaluation.

Preserve every original LSTM/baseline result. Report false alerts, misses, conditional delays and spatial errors for the revision, including adverse comparisons. Quantify descriptive uncertainty by resampling calendar-month blocks of already matched event/alert outcomes. Such intervals do not establish independence, generalisation or field reliability.

Search for genuinely measured external evidence. Document exclusions: laboratory-induced leaks are measured laboratory evidence, not in-service utility validation; precomputed anomaly-score datasets with whole-dataset label-based feature selection cannot validate an independent raw-pressure deployment. Do not infer exact leak onsets or locations from a ±7-day proximity label.

Project completion means an executable, tested application and documented evidence. It does not guarantee acceptable field performance or claim that real-world validation exists where the data cannot support it.
