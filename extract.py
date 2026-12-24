"""Receipt field extraction backends.

Two backends, same output schema:
- rule:   deterministic regex extractor over OCR text. Used for CI / no-model
          runs and as the honest baseline in RESULTS.md. It is NOT VisionPsy.
- visionpsy: official Transformers path for qvac/VisionPsy2-850M
          (image before question, enable_thinking=False, greedy decoding),
          per https://huggingface.co/qvac/VisionPsy2-850M#usage .
          Lazy-imported; needs transformers>=5.9, torch>=2.4, torchvision and
          the model weights (BF16 ~1.7GB, or GGUF Q4_K_M 578MB via llama.cpp).
"""
import json
import re
from pathlib import Path

PROMPT = (Path(__file__).parent / "prompt.txt").read_text(encoding="utf-8").strip()

MONEY = r"([-+]?)\$?\s*(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})"


def _money(sign, s):
    v = round(float(s.replace(",", "")), 2)
    return -v if sign == "-" else v


def _coerce_money(v):
    """Model JSON may emit '$12.53', '1,234.56', '(5.40)' or junk.
    Coerce deterministically; unparseable -> None (flagged downstream,
    never guessed, never crashes the pipeline)."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = str(v).strip()
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace(",", "").replace("$", "").replace("€", "")
    s = s.replace("£", "").strip()
    try:
        out = round(float(s), 2)
    except ValueError:
        return None
    return -abs(out) if neg else out


def extract_rule(ocr_text: str) -> dict:
    """Baseline extractor over plain OCR text (mock path, clearly labelled)."""
    lines = [ln.strip() for ln in ocr_text.splitlines() if ln.strip()]
    merchant = lines[0] if lines else None
    date = None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", ocr_text) or re.search(
        r"(\d{1,2})/(\d{1,2})/(\d{4})", ocr_text)
    if m and len(m.group(1)) == 4:
        date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    elif m:
        date = f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"

    def labelled(*labels):
        for ln in lines:
            low = ln.lower()
            if any(low.startswith(lab) for lab in labels):
                mm = re.search(MONEY + r"\s*$", ln)
                if mm:
                    return _money(mm.group(1), mm.group(2))
        return None

    subtotal = labelled("subtotal", "sub total")
    tax = labelled("tax", "vat", "sales tax")
    tip = labelled("tip", "gratuity")
    total = labelled("total", "amount due", "balance due", "grand total")
    skip = ("subtotal", "sub total", "tax", "vat", "total", "amount due",
            "balance due", "grand total", "tip", "gratuity", "change", "cash", "card", "visa")
    items = []
    for ln in lines[1:]:
        low = ln.lower()
        if any(low.startswith(s) for s in skip) or re.search(r"\d{4}-\d{2}-\d{2}", ln):
            continue
        mm = re.match(r"(.+?)\s+" + MONEY + r"\s*$", ln)
        if mm and not re.fullmatch(r"[\d\s./:-]+", mm.group(1)):
            items.append({"name": mm.group(1).strip(), "amount": _money(mm.group(2), mm.group(3))})
    return {
        "merchant": merchant, "date": date, "currency": "USD",
        "items": items, "subtotal": subtotal, "tax": tax, "tip": tip, "total": total,
        "evidence": {"total": "rule: line labelled TOTAL", "date": "rule: date regex"},
        "backend": "rule-baseline (NOT VisionPsy)",
    }


def extract_visionpsy(image_path: str, model_id: str = "qvac/VisionPsy2-850M") -> dict:
    """Official VisionPsy2 Transformers inference. Raises if deps/weights absent."""
    import torch  # noqa: F401  (lazy: only needed for the real model path)
    from transformers import AutoModelForImageTextToText, AutoProcessor

    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModelForImageTextToText.from_pretrained(
        model_id, dtype=torch.bfloat16, device_map="auto")
    messages = [{"role": "user", "content": [
        {"type": "image", "url": image_path},          # image BEFORE question
        {"type": "text", "text": PROMPT},
    ]}]
    inputs = processor.apply_chat_template(
        messages, add_generation_prompt=True, tokenize=True, return_dict=True,
        return_tensors="pt", enable_thinking=False,   # official recommendation
    ).to(model.device)
    out = model.generate(**inputs, max_new_tokens=512, do_sample=False)
    raw = processor.decode(out[0, inputs["input_ids"].shape[1]:],
                           skip_special_tokens=True)
    data = normalize(json.loads(raw[raw.index("{"):raw.rindex("}") + 1]))
    data["backend"] = f"VisionPsy2 via Transformers ({model_id})"
    data["raw_model_answer"] = raw
    return data


def normalize(data: dict) -> dict:
    """Coerce model JSON to schema; missing fields -> None, never guessed."""
    raw_date = data.get("date")
    if raw_date:
        ds = str(raw_date).strip()
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", ds)
        m2 = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", ds)
        if m:  # MM/DD/YYYY per prompt; deterministic format change only
            raw_date = f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
        elif m2:
            raw_date = f"{m2.group(1)}-{int(m2.group(2)):02d}-{int(m2.group(3)):02d}"
        # ambiguous DD.MM.YYYY etc. left as-is -> validate() flags it
    out = {"merchant": data.get("merchant"), "date": raw_date,
           "currency": data.get("currency") or "USD", "items": [],
           "subtotal": data.get("subtotal"), "tax": data.get("tax"),
           "tip": data.get("tip"), "total": data.get("total"),
           "evidence": data.get("evidence") or {}}
    for it in data.get("items") or []:
        if isinstance(it, dict):
            amt = _coerce_money(it.get("amount"))
            if amt is not None:
                out["items"].append({"name": str(it.get("name", "")).strip(),
                                     "amount": amt})
    for k in ("subtotal", "tax", "tip", "total"):
        out[k] = _coerce_money(out[k])
    return out
