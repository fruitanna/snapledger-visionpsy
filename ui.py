#!/usr/bin/env python3
"""SnapLedger local UI — stdlib only, binds 127.0.0.1, fully offline.

  python3 ui.py [--port 8765]
Upload a receipt image (VisionPsy2 GGUF backend) or paste OCR text
(rule baseline, labelled NOT VisionPsy) -> field cards -> validation
flags -> human correction (logged) -> SQLite ledger + monthly summary.
"""
import argparse
import base64
import html
import json
import sqlite3
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import app as core
from extract import extract_rule

HERE = Path(__file__).parent
SAMPLES = sorted((HERE / "samples").glob("*.png"))

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SnapLedger — offline receipt bookkeeping</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#f6f3ee;color:#222}
header{background:#2d4a3e;color:#fff;padding:14px 20px}
header b{font-size:20px} header span{opacity:.85;font-size:13px;margin-left:8px}
main{max-width:980px;margin:18px auto;padding:0 14px;display:grid;gap:16px}
.card{background:#fff;border-radius:12px;padding:16px;box-shadow:0 1px 4px #0002}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:720px){.grid{grid-template-columns:1fr}}
img.receipt{max-width:100%;border:1px solid #ddd;border-radius:8px}
.field{display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px dashed #e5e0d8}
.flag{background:#fff3cd;border:1px solid #e6c65c;border-radius:8px;padding:8px;margin:6px 0}
.ok{background:#e6f4ea;border:1px solid #7fb98e;border-radius:8px;padding:8px;margin:6px 0}
button{background:#2d4a3e;color:#fff;border:0;border-radius:8px;padding:9px 16px;cursor:pointer}
input,textarea,select{padding:8px;border:1px solid #ccc;border-radius:8px;width:100%;box-sizing:border-box}
table{width:100%;border-collapse:collapse}td,th{padding:6px;border-bottom:1px solid #eee;text-align:left}
small{color:#666} .samples img{width:120px;margin:4px;cursor:pointer;border-radius:6px}
</style></head><body>
<header><b>SnapLedger</b><span>offline · VisionPsy2-850M on-device · receipts never leave this machine</span></header>
<main>
<section class="card"><h3>1 · Add a receipt</h3>
<div class="grid"><div>
<label>Receipt photo (VisionPsy2 GGUF)</label>
<input type="file" id="photo" accept="image/*">
<p><button onclick="runPhoto()">Extract with VisionPsy2</button></p>
<div class="samples"><small>or try a synthetic sample:</small><br>__SAMPLES__</div>
</div><div>
<label>…or paste OCR text (rule baseline — NOT VisionPsy, for CI/demo)</label>
<textarea id="ocr" rows="9" placeholder="SUNNY MARKET&#10;2026-12-20&#10;Milk 4.50&#10;Subtotal 14.50&#10;Tax 1.16&#10;Total 15.66"></textarea>
<p><button onclick="runText()">Extract (baseline)</button></p>
</div></div><p id="status"><small>Model runs locally via llama.cpp; first run can take a minute on CPU.</small></p></section>
<section class="card" id="result" hidden><h3>2 · Check the fields</h3>
<div class="grid"><div id="preview"></div><div id="fields"></div></div>
<div id="flags"></div>
<h4>Correct a flagged field (logged, never silent)</h4>
<div class="grid"><input id="corrField" placeholder="field, e.g. total">
<input id="corrValue" placeholder="value, e.g. 13.50"></div>
<p><button onclick="save()">Confirm &amp; save to ledger</button></p></section>
<section class="card"><h3>3 · Ledger (local SQLite)</h3><div id="ledger">…</div></section>
</main><script>
let current=null;
const $=id=>document.getElementById(id);
async function post(path,body){const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});return r.json();}
function show(entry,imgSrc){current=entry;$('result').hidden=false;
 $('preview').innerHTML=imgSrc?`<img class="receipt" src="${imgSrc}">`:'<small>text input</small>';
 const rows=[['Merchant',entry.merchant],['Date',entry.date],['Subtotal',entry.subtotal],['Tax',entry.tax],['Tip',entry.tip],['Total',entry.total],['Category',entry.category],['Backend',entry.backend]];
 $('fields').innerHTML=rows.map(r=>`<div class="field"><span>${r[0]}</span><b>${r[1]??'—'}</b></div>`).join('')
  +'<h4>Items</h4>'+(entry.items||[]).map(i=>`<div class="field"><span>${i.name}</span><span>${i.amount}</span></div>`).join('');
 $('flags').innerHTML=entry.flags&&entry.flags.length?entry.flags.map(f=>`<div class="flag">⚠ ${f}</div>`).join(''):'<div class="ok">✓ validation passed (items sum, subtotal+tax+tip=total, date sane)</div>';
 if(entry.suggested_total)$('flags').innerHTML+=`<div class="flag">Suggested total from subtotal+tax: <b>${entry.suggested_total}</b> — confirm it below, the model did not guess.</div>`;
 $('status').innerHTML='<small>Extraction done. Review, correct if flagged, then save.</small>';}
async function runPhoto(){const f=$('photo').files[0];if(!f)return alert('choose a photo first');
 const b64=await new Promise(res=>{const r=new FileReader();r.onload=()=>res(r.result);r.readAsDataURL(f);});
 $('status').textContent='Running VisionPsy2 locally…';
 const out=await post('/api/extract',{image_b64:b64,name:f.name});
 if(out.error)return $('status').textContent='Error: '+out.error; show(out.entry,b64);}
async function runSample(name){$('status').textContent='Running VisionPsy2 locally…';
 const out=await post('/api/sample',{name});
 if(out.error)return $('status').textContent='Error: '+out.error; show(out.entry,'/samples/'+name);}
async function runText(){const out=await post('/api/extract_text',{text:$('ocr').value});
 if(out.error)return $('status').textContent='Error: '+out.error; show(out.entry,null);}
async function save(){const body={entry:current};
 if($('corrField').value)body.correction={field:$('corrField').value,value:$('corrValue').value};
 const out=await post('/api/save',body);
 $('status').innerHTML='<small>Saved as ledger #'+out.ledger_id+(out.corrections.length?' · correction logged: '+JSON.stringify(out.corrections):'')+'</small>';
 loadLedger();}
async function loadLedger(){const d=await (await fetch('/api/ledger')).json();
 $('ledger').innerHTML=d.rows.length?'<table><tr><th>#</th><th>Merchant</th><th>Date</th><th>Total</th><th>Category</th><th>Review</th></tr>'
 +d.rows.map(r=>`<tr><td>${r[0]}</td><td>${r[1]??''}</td><td>${r[2]??''}</td><td>${r[3]??'—'}</td><td>${r[4]}</td><td>${r[5]?'⚠':'✓'}</td></tr>`).join('')+'</table>'
 +'<p>'+d.summary.map(s=>`${s[0]} ${s[1]}: ${s[2]} entries, $${s[3]}`).join(' · ')+'</p>':'<small>empty — add a receipt above</small>';}
loadLedger();
</script></body></html>"""


def ledger_rows():
    if not core.DB.exists():
        return {"rows": [], "summary": []}
    con = sqlite3.connect(core.DB)
    try:
        rows = con.execute("SELECT id,merchant,date,total,category,needs_review"
                           " FROM entries ORDER BY id DESC").fetchall()
        summary = con.execute("SELECT substr(date,1,7),category,COUNT(*),"
                              "ROUND(SUM(total),2) FROM entries GROUP BY 1,2").fetchall()
    except sqlite3.OperationalError:
        rows, summary = [], []
    con.close()
    return {"rows": rows, "summary": summary}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            samples = "".join(
                f'<img src="/samples/{p.name}" title="{html.escape(p.name)}"'
                f' onclick="runSample(\'{p.name}\')">' for p in SAMPLES)
            body = PAGE.replace("__SAMPLES__", samples).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/samples/"):
            p = HERE / "samples" / Path(self.path).name
            if p.exists() and p.suffix == ".png":
                body = p.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404)
        elif self.path == "/api/ledger":
            self._json(ledger_rows())
        else:
            self.send_error(404)

    def do_POST(self):
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/extract_text":
                entry = core.validate(extract_rule(data["text"]))
                self._json({"entry": entry})
            elif self.path in ("/api/extract", "/api/sample"):
                from gguf_backend import extract_gguf
                if self.path == "/api/sample":
                    img = HERE / "samples" / Path(data["name"]).name
                    entry = core.validate(extract_gguf(str(img)))
                else:
                    raw = base64.b64decode(data["image_b64"].split(",", 1)[-1])
                    suffix = Path(data.get("name", "receipt.jpg")).suffix or ".jpg"
                    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as fh:
                        fh.write(raw)
                        tmp = fh.name
                    entry = core.validate(extract_gguf(tmp))
                self._json({"entry": entry})
            elif self.path == "/api/save":
                entry = data["entry"]
                entry.setdefault("corrections", [])
                corr = data.get("correction")
                if corr and corr.get("field"):
                    field, value = corr["field"], corr["value"]
                    old = entry.get(field)
                    entry[field] = float(value) if field in (
                        "total", "subtotal", "tax", "tip") else value
                    entry["corrections"].append({"field": field, "from": old,
                                                  "to": entry[field]})
                core.validate(entry)
                entry["ledger_id"] = core.save(entry)
                self._json({"ledger_id": entry["ledger_id"],
                            "corrections": entry["corrections"]})
            else:
                self.send_error(404)
        except Exception as exc:  # surfaced to UI, never swallowed
            self._json({"error": str(exc)[:1500]}, 500)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    print(f"SnapLedger UI http://127.0.0.1:{args.port} (offline, local only)")
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
