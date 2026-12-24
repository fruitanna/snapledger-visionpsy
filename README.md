# SnapLedger — offline receipt bookkeeping with VisionPsy2

Photo of a receipt → **VisionPsy2-850M** (on-device, no network) extracts
merchant / date / items / subtotal / tax / tip / total as JSON → deterministic
validation (items sum, subtotal+tax+tip=total, date sanity) → flagged fields
go to a human correction step (always logged) → local SQLite ledger +
monthly category summary. Receipts never leave the device.

Track: **01 · Everyday apps** (VisionPsy Hackathon, DoraHacks).

## Run (no model needed — rule baseline, for CI/reproducibility)

```bash
python3 app.py demo            # 3 synthetic samples end-to-end + summary
python3 -m unittest discover -s tests -v
python3 app.py add samples/receipt1_grocery.txt
python3 app.py add samples/receipt3_tricky.txt --correct total=13.50
python3 app.py summary
```

The rule backend reads OCR text and is an honest baseline only — it is
labelled `rule-baseline (NOT VisionPsy)` in every output record.

## Run with the real model

```bash
pip install "transformers>=5.9" "torch>=2.4" torchvision pillow
python3 app.py add samples/receipt1_grocery.png --backend visionpsy
```

- Model: `qvac/VisionPsy2-850M` (Apache-2.0), image before question,
  `enable_thinking=False`, greedy decoding — official usage pattern.
- Weights: BF16 checkpoint ~1.7 GB; 4-bit GGUF build 578 MB
  (`qvac/VisionPsy2-850M-GGUF`, llama.cpp) for phone-class devices
  (official: 1.2 GB RAM, <4 s full answer on Galaxy S26+).
- Prompt: see `prompt.txt` (JSON-only, null instead of guessing,
  evidence field for total/date location).

## What each part does

| Part | Role |
|---|---|
| VisionPsy2-850M | Reads the photo: OCR + layout semantics (subtotal vs tax vs tip vs total), structured JSON |
| `extract.py` | Two backends, one schema: VisionPsy / rule baseline |
| `app.py validate()` | Deterministic checks; flags, never silently fixes |
| correction step | Human confirms flagged fields; every correction logged |
| SQLite ledger | Local storage, monthly category summary |

Results and the tricky case: see `RESULTS.md`. All sample receipts are
synthetic (`make_samples.py`), no personal data.

## Real model (GGUF, verified 2026-12-22)
```bash
# 1) llama.cpp release binary (llama-mtmd-cli) + weights (578 MB total)
hf download qvac/VisionPsy2-850M-GGUF \
  VisionPsy2-850M-q4_k_m-imat.gguf mmproj-VisionPsy2-850M-q8.gguf \
  --local-dir ../models
# 2) run
python3 app.py add samples/receipt2_cafe.png --backend gguf
python3 ui.py            # local UI http://127.0.0.1:8765 (offline)
```
- Verified on Linux VM (CPU only, `-ngl 0`, `--jinja`, temp 0): all 3 samples
  produced parseable JSON; see RESULTS.md for verbatim raw answers, including
  the failures validation caught. ~1-4 min/image on this shared CPU;
  official phone figure is <4 s (Galaxy S26+).
- Env overrides: `SNAPLEDGER_LLAMA_CLI`, `SNAPLEDGER_MODEL`, `SNAPLEDGER_MMPROJ`.
- Demo: `demo.mp4` (106 s, real outputs only) / `demo.gif`.

## Judging-dimension map (self-assessment, verify vs official rubric)

| Dimension | Evidence in this repo | Known gap |
|---|---|---|
| Real model use | GGUF VisionPsy2-850M run on 3 samples, verbatim raw answers in `RESULTS.md` | CPU VM ~1-4 min/img; phone <4 s is official figure, not re-measured here |
| Extraction quality | Cafe sample fully correct incl. tip/total separation; grocery + tricky failures kept, not hidden | Missing-decimal (450 vs 4.50) and merchant misread remain model errors |
| Safety / no silent errors | `validate()` flags sum mismatch, missing decimal, unreadable total -> `needs_review`; corrections logged; 17 unit tests incl. string-money, discount/refund signs, junk amounts | No duplicate-receipt detection yet |
| Privacy / on-device | Offline UI + SQLite, no network/account; rule baseline labelled NOT VisionPsy | No encryption at rest |
| Reproducibility | `python3 app.py demo`, `python3 -m unittest discover -s tests -v` (17 tests), synthetic samples | Weights (578 MB) downloaded separately, not in repo |
| Demo | `demo.mp4` 106 s, real outputs incl. failure case | YouTube upload pending |
