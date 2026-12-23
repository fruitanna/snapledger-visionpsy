#!/usr/bin/env python3
"""SnapLedger - offline receipt bookkeeping prototype (VisionPsy hackathon).

Pipeline: receipt photo -> VisionPsy2 field extraction (or rule baseline for
CI) -> deterministic validation -> human correction -> local SQLite ledger.
No network, no account, data never leaves the device.

Usage:
  python3 app.py demo                      # run 3 synthetic samples end-to-end
  python3 app.py add samples/receipt1.txt  # rule backend over OCR text
  python3 app.py add photo.jpg --backend visionpsy
  python3 app.py add samples/receipt3_tricky.txt --correct total=13.50
  python3 app.py summary                   # monthly totals by category
"""
import argparse
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

from extract import extract_rule, extract_visionpsy

HERE = Path(__file__).parent
DB = HERE / "ledger.db"
TOL = 0.02  # rounding tolerance for sum checks

CATEGORIES = {
    "groceries": ["market", "grocery", "foods", "mart", "milk", "bread", "eggs"],
    "dining": ["cafe", "coffee", "restaurant", "burger", "pizza", "bakery"],
    "transport": ["gas", "fuel", "transit", "parking", "taxi"],
    "household": ["hardware", "pharmacy", "drug", "home"],
}


def categorize(entry: dict) -> str:
    hay = (entry.get("merchant") or "").lower() + " " + " ".join(
        i["name"].lower() for i in entry.get("items", []))
    for cat, keys in CATEGORIES.items():
        if any(k in hay for k in keys):
            return cat
    return "other"


def validate(entry: dict) -> dict:
    """Deterministic checks. Returns flags; never silently 'fixes' numbers."""
    flags = []
    items_sum = round(sum(i["amount"] for i in entry.get("items", [])), 2)
    entry["items_sum"] = items_sum
    sub, tax, total = entry.get("subtotal"), entry.get("tax"), entry.get("total")
    tip = entry.get("tip") or 0
    if total is None:
        flags.append("total_missing_or_unreadable")
        if sub is not None and tax is not None:
            entry["suggested_total"] = round(sub + tax + tip, 2)
            flags.append(f"suggested_total_from_subtotal_plus_tax={entry['suggested_total']}")
    else:
        if sub is not None and abs(items_sum - sub) > TOL:
            flags.append(f"items_sum {items_sum} != subtotal {sub}")
        if sub is not None and tax is not None and abs(sub + tax + tip - total) > TOL:
            flags.append(f"subtotal+tax+tip {round(sub+tax+tip,2)} != total {total}")
    for k in ("subtotal", "total"):
        v = entry.get(k)
        if v is not None and v >= 100 and total is not None and total < 100:
            flags.append(f"possible_missing_decimal_point:{k}={v}")
    if entry.get("date"):
        try:
            d = date.fromisoformat(entry["date"])
            if d > date.today():
                flags.append("date_in_future")
        except ValueError:
            flags.append("date_unparseable")
    else:
        flags.append("date_missing")
    if not entry.get("merchant"):
        flags.append("merchant_missing")
    entry["flags"] = flags
    entry["needs_review"] = bool(flags)
    entry["category"] = categorize(entry)
    return entry


def save(entry: dict) -> int:
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS entries(
        id INTEGER PRIMARY KEY, merchant TEXT, date TEXT, currency TEXT,
        total REAL, category TEXT, needs_review INTEGER, payload TEXT)""")
    cur = con.execute(
        "INSERT INTO entries(merchant,date,currency,total,category,needs_review,payload)"
        " VALUES(?,?,?,?,?,?,?)",
        (entry.get("merchant"), entry.get("date"), entry.get("currency"),
         entry.get("total"), entry["category"], int(entry["needs_review"]),
         json.dumps(entry, ensure_ascii=False)))
    con.commit()
    rid = cur.lastrowid
    con.close()
    return rid


def process(path: str, backend: str, corrections: dict) -> dict:
    if backend == "visionpsy":
        entry = extract_visionpsy(path)
    elif backend == "gguf":
        from gguf_backend import extract_gguf
        entry = extract_gguf(path)
    else:
        entry = extract_rule(Path(path).read_text(encoding="utf-8"))
    entry["source"] = path
    pre = validate({**entry, "items": list(entry.get("items", []))})
    entry["flags_before_correction"] = pre["flags"]
    entry["suggested_total"] = pre.get("suggested_total")
    entry["corrections"] = []
    for field, value in corrections.items():  # human-in-the-loop, always logged
        old = entry.get(field)
        entry[field] = float(value) if field in ("total", "subtotal", "tax", "tip") else value
        entry["corrections"].append({"field": field, "from": old, "to": entry[field]})
    validate(entry)
    entry["ledger_id"] = save(entry)
    return entry


def show(entry: dict) -> None:
    print(json.dumps(entry, indent=2, ensure_ascii=False))
    status = "NEEDS REVIEW: " + "; ".join(entry["flags"]) if entry["needs_review"] else "OK"
    print(f"-> ledger #{entry['ledger_id']}  {entry.get('merchant')}  "
          f"{entry.get('date')}  total={entry.get('total')}  "
          f"category={entry['category']}  [{status}]")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo")
    sub.add_parser("summary")
    p_add = sub.add_parser("add")
    p_add.add_argument("path")
    p_add.add_argument("--backend", choices=["rule", "visionpsy", "gguf"], default="rule")
    p_add.add_argument("--correct", action="append", default=[],
                       help="field=value human correction, logged (repeatable)")
    args = ap.parse_args()

    if args.cmd == "demo":
        if DB.exists():
            DB.unlink()
        plan = [("samples/receipt1_grocery.txt", {}),
                ("samples/receipt2_cafe.txt", {}),
                ("samples/receipt3_tricky.txt", {"total": "13.50"})]  # folded total
        for rel, corr in plan:
            print(f"\n=== {rel} (corrections: {corr or 'none'}) ===")
            show(process(str(HERE / rel), "rule", corr))
        return summary()
    if args.cmd == "add":
        corr = dict(kv.split("=", 1) for kv in args.correct)
        show(process(args.path, args.backend, corr))
        return 0
    if args.cmd == "summary":
        return summary()
    return 1


def summary() -> int:
    if not DB.exists():
        print("ledger empty")
        return 0
    con = sqlite3.connect(DB)
    rows = con.execute(
        "SELECT substr(date,1,7), category, COUNT(*), ROUND(SUM(total),2)"
        " FROM entries GROUP BY 1,2 ORDER BY 1,2").fetchall()
    review = con.execute(
        "SELECT COUNT(*) FROM entries WHERE needs_review=1").fetchone()[0]
    con.close()
    print("\n=== monthly summary (local SQLite) ===")
    for month, cat, n, total in rows:
        print(f"{month}  {cat:<10} {n} entries  ${total}")
    print(f"entries still needing review: {review}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
