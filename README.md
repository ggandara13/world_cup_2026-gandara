# World Cup 2026 — Match Outcome Prediction

**End-to-end pipeline: official FIFA match-report PDFs → structured datasets → calibrated win/draw/loss probabilities for the knockout rounds.** Built live during the 2026 tournament; the Round-of-16 predictions in the notebook were generated before those matches kicked off.

by **Gerardo Gandara** · [github.com/ggandara13](https://github.com/ggandara13)

## What's in here

| path | contents |
|---|---|
| `wc2026_worldcup_prediction.ipynb` | The full analysis: data engineering, EDA, feature design, model bake-off, held-out evaluation, predictions |
| `data/` | Extracted datasets — 88 matches × 130+ team metrics, 5,520 player-match rows, FIFA pre-tournament ratings |
| `src/parser.py` | PDF → team-level extraction (title-anchored, robust to extra-time page shifts) |
| `src/extract_players.py` | Player tables — includes the decoder for FIFA's obfuscated numeral font (digits remapped to Unicode private-use codepoints `U+E071–U+E07A`) |
| `requirements.txt` | Python dependencies |

## Highlights

- **Data engineering with verification.** Every extractor was validated against a hand-transcribed ground truth of Match 1 before being trusted on the other 87 PDFs — team parser 30/30 on key statistics, player extractor ~620 cells with zero mismatches. The extracted Golden Boot leader matches contemporary press reports.
- **Leakage-free by construction.** Every feature is an expanding mean over *prior* matches only; the pre-tournament FIFA edition is used because the live ranking already contains World Cup results.
- **Lineup-aware predictions.** `predict_match(team1, team2, lineup1, lineup2)` aggregates each named XI's prior per-match production, answering *"Team 1 with these players vs Team 2 with those players."*
- **Model selection as evidence, not assertion.** A leave-one-out bake-off (dummy, default logistic, regularized logistic ± shrinkage calibration, random forest, gradient boosting, Poisson goals) shows *why* the heavily regularized linear model wins at n=48 — the default logistic scores 2.9 in log-loss versus 1.2 for the winner.
- **Honest evaluation.** True held-out test on the Round of 32: advancement AUC 0.78, Brier 0.20 (coin flip = 0.25). Misses concentrate on penalty shootouts, which the model deliberately prices near 50/50 — three observed shootouts is not a training set.

## Reproduce

```bash
pip install -r requirements.txt
jupyter notebook wc2026_worldcup_prediction.ipynb   # runs from data/ as-is
```

To rebuild the datasets from scratch, place the FIFA Post Match Summary Report PDFs (not redistributed, ~240 MB) under `pdfs/` and run `python src/parser.py` then `python src/extract_players.py`.
