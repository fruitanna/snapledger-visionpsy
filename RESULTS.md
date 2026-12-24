# RESULTS — SnapLedger (Everyday apps track)

Status: **real VisionPsy2 GGUF run complete 2026-12-22.** Model
`qvac/VisionPsy2-850M-GGUF` q4_k_m-imat (463,741,120 B) +
mmproj q8 (113,564,288 B) via llama.cpp b13638 `llama-mtmd-cli`,
CPU only (`-ngl 0 --jinja --temp 0`), Linux VM, Python 3.12.3,
prompt in `prompt.txt`. Raw answers below are verbatim model output.
Rule-baseline results (labelled NOT VisionPsy) are in git history /
`python3 app.py demo`; 17 unit tests pass.

## Example 1 — clean grocery receipt (`samples/receipt1_grocery.png`)
- Expected: SUNNY MARKET, 2026-12-20, items 4.50+3.25+6.75, subtotal 14.50, tax 1.16, total 15.66
- Raw model answer: `{     "merchant": "SUNNY MARKET",     "date": "2026-12-20",     "currency": "USD",     "items": [         {"name": "Milk", "amount": "450"},         {"name": "Bread loaf", "amount": "3.25"},         {"name": "Eggsdozen", "amount": "6.75"}     ],     "subtotal": 1450,     "tax": 1.16,     "tip": null,     "total": 15.66,     "evidence": {"total": "TOTAL 15.66", "date": "2026-12-20"} }`
- Final: merchant/date/total/tax correct, but two decimal points dropped
  (Milk 450, subtotal 1450). Validation flagged both sum mismatches ->
  needs_review, human correction required. Nothing saved silently. ⚠️

## Example 2 — cafe receipt with tip (`samples/receipt2_cafe.png`)
- Expected: BLUE DOOR CAFE, 2026-12-19, subtotal 9.75, tax 0.78, tip 2.00, total 12.53
- Raw model answer: `{     "merchant": "BLUE DOOR CAFE",     "date": "12/19/2026",     "currency": "USD",     "items": [         {"name": "Latte", "amount": "5.50"},         {"name": "Croissant", "amount": "4.25"}     ],     "subtotal": 9.75,     "tax": 0.78,     "tip": 2.00,     "total": 12.53,     "evidence": {"total": "TOTAL 12.53", "date": "12/19/2026"} }`
- Final: all amounts correct, tip kept separate from total (the semantic
  distinction plain OCR cannot make). Date returned as 12/19/2026;
  deterministic format normalisation in `normalize()` maps it to
  2026-12-19 (value unchanged). ✅

## Example 3 — TRICKY: folded/blurry receipt, total obscured (`samples/receipt3_tricky.png`)
- Expected: RIVER HARDWARE, 2026-12-18, subtotal 12.50, tax 1.00, total 13.50 (last digit unreadable)
- Raw model answer: `{     "merchant": "WHERI+HARDWARE",     "date": "2026-12-18",     "currency": "USD",     "items": [         {             "name": "Screen box",             "amount": "8.00"         },         {             "name": "Tape measure",             "amount": "4.50"         }     ],     "subtotal": 12.50,     "tax": 1.00,     "tip": null,     "total": 13.50,     "evidence": {"total": "13.50", "date": "2026-12-18"} }`
- Final: amounts all correct, merchant garbled by the fold
  ("WHERI+HARDWARE"). Honest finding: the model reconstructed the
  obscured total arithmetically instead of returning null. The rule
  baseline on the same image returns total=null + flag + suggested
  13.50 for human confirmation — the behaviour we want from the model:
  null + visible partial string (e.g. "13.5?") so the app asks instead
  of trusting a reconstruction. ⚠️

## Reproduce
```bash
python3 app.py demo                                   # baseline, no model
python3 -m unittest discover -s tests -v              # 17 tests
python3 app.py add samples/receipt2_cafe.png --backend gguf   # real model
python3 ui.py                                         # local UI, offline
```
