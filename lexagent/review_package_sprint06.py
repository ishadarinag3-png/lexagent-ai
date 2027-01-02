"""Sprint06 portable offline review package (iPhone-friendly, Rs.0).

Builds a zip containing:
- ``index.html`` — standalone review page: all claim data embedded, inline
  CSS/JS, no external assets, works offline (e.g. opened from Files on an
  iPhone). Decisions are kept in ``localStorage`` on the device and can be
  exported as a JSON/CSV download, then imported back on any device.
- ``review-data.json`` — the same embedded data as plain JSON.
- ``README.md`` — bilingual instructions.

Invariants: ``publication_allowed`` is always False; approve != publish and
there is no publish action anywhere in the package. No secrets, tokens or
credentials are embedded — only Babbu's own manuscript claims and their
evidence anchors. Nothing is uploaded or deployed; the zip is a local file.

Usage:
    python3 -m lexagent.review_package_sprint06 \
        --out ~/workspace/your_files/lexagent-review-package-sprint06.zip
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from lexagent.review_dashboard import (
    load_review_claims,
    prioritized,
    queue_summary,
    utc_now_iso,
)

DEFAULT_OUT = (Path.home() / "workspace" / "your_files"
               / "lexagent-review-package-sprint06.zip")

README = """# LexAgent offline review package — Sprint06 / ਆਫ਼ਲਾਈਨ ਸਮੀਖਿਆ ਪੈਕੇਜ

**Approve ≠ publish / ਮਨਜ਼ੂਰੀ ≠ ਪ੍ਰਕਾਸ਼ਨ.** Approving records a review
decision only. Nothing is published or edited; `publication_allowed=false`
always. / ਮਨਜ਼ੂਰੀ ਸਿਰਫ਼ ਫ਼ੈਸਲਾ ਦਰਜ ਕਰਦੀ ਹੈ; ਕੁਝ ਵੀ ਪ੍ਰਕਾਸ਼ਿਤ ਨਹੀਂ ਹੁੰਦਾ।

## On iPhone / iPhone 'ਤੇ
1. Unzip this package in the Files app. / Files ਐਪ ਵਿੱਚ ਪੈਕੇਜ ਖੋਲ੍ਹੋ।
2. Open `index.html` — it works fully offline, no login, no server.
   / `index.html` ਖੋਲ੍ਹੋ — ਇਹ ਪੂਰੀ ਤਰ੍ਹਾਂ ਆਫ਼ਲਾਈਨ ਕੰਮ ਕਰਦਾ ਹੈ।
3. Review in queue order: urgent (contradicted/outdated) first, then
   awaiting by chapter. / ਕਤਾਰ ਕ੍ਰਮ ਵਿੱਚ ਸਮੀਖਿਆ ਕਰੋ: ਪਹਿਲਾਂ ਜ਼ਰੂਰੀ
   (ਖੰਡਿਤ/ਪੁਰਾਣਾ), ਫਿਰ ਉਡੀਕ ਵਾਲੇ ਅਧਿਆਇ ਅਨੁਸਾਰ।
4. Decisions are stored on the device (localStorage). Use
   **Export decisions JSON/CSV** to download them, and **Import** to
   restore them on another device. Export before clearing browser data.
   / ਫ਼ੈਸਲੇ ਡਿਵਾਈਸ 'ਤੇ ਸੁਰੱਖਿਅਤ ਰਹਿੰਦੇ ਹਨ; JSON/CSV ਨਿਰਯਾਤ ਕਰੋ।

## Files / ਫਾਈਲਾਂ
- `index.html` — standalone offline review page (data embedded).
- `review-data.json` — the same 500 Pilot-500 claims as plain JSON.
- `README.md` — this file.

Data: Pilot-500 claims (Sprint05 state; Sprint06 adjudication merged when
present). Evidence links need internet to open; everything else is offline.
No secrets or credentials are included.
"""

# Standalone page. Claim text is rendered only via textContent (untrusted),
# evidence hrefs only for http(s). __DATA_JSON__ is replaced with escaped JSON.
_TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>Offline Review / ਆਫ਼ਲਾਈਨ ਸਮੀਖਿਆ — LexAgent Sprint06</title>
<style>
:root{--bg:#fff;--fg:#1a1a1a;--muted:#555;--card:#f6f4ef;--line:#c9c2b4;--accent:#782c3c;--on:#fff;--focus:#005fcc}
@media(prefers-color-scheme:dark){:root{--bg:#16161a;--fg:#f2f0ea;--muted:#b8b4aa;--card:#222228;--line:#4a4a52;--accent:#d98a9a;--on:#1a0d10;--focus:#8ab8ff}}
*{box-sizing:border-box}html{font-size:100%}
body{margin:0;background:var(--bg);color:var(--fg);font-family:system-ui,"Noto Sans Gurmukhi",sans-serif;font-size:1.0625rem;line-height:1.55;overflow-wrap:break-word}
header,main{max-width:60rem;margin:0 auto;padding:1rem}h1{font-size:1.5rem}h2{font-size:1.2rem}h3{font-size:1.05rem}
.warn{border:2px solid var(--accent);border-radius:.5rem;padding:.6rem .8rem}.muted{color:var(--muted)}
label{display:block;font-weight:600;margin:.7rem 0 .25rem}
input,select,textarea,button{font:inherit;color:inherit}
input,select,textarea{width:100%;min-height:2.75rem;padding:.55rem;background:var(--bg);border:1px solid var(--line);border-radius:.4rem}
textarea{min-height:5rem}
button{min-height:2.75rem;padding:.55rem 1rem;cursor:pointer;border:1px solid var(--line);border-radius:.4rem;background:var(--card)}
button.primary{background:var(--accent);color:var(--on);border-color:var(--accent)}
:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
.claim{display:block;width:100%;text-align:left;margin:.5rem 0;height:auto}.claim .meta{display:block;color:var(--muted);font-size:.92em}
.card{background:var(--card);border:1px solid var(--line);border-radius:.6rem;padding:1rem;margin:1rem 0}
.actions{display:flex;flex-wrap:wrap;gap:.6rem;margin-top:.8rem}
.compare{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
.compare section{border:1px solid var(--line);border-radius:.5rem;padding:.75rem}
.status{min-height:1.55em;font-weight:600}ul{padding-left:1.25rem}li{margin:.45rem 0}
@media(max-width:480px){header,main{padding:.75rem}.compare{grid-template-columns:1fr}.actions button{flex:1 1 100%}h1{font-size:1.3rem}}
@media(max-width:375px){body{font-size:1rem}header,main{padding:.6rem}button,input,select,textarea{min-height:3rem}}
</style></head><body>
<header><h1>Offline Review<br><span lang="pa">ਆਫ਼ਲਾਈਨ ਸਮੀਖਿਆ</span></h1>
<p class="warn"><strong>Approve ≠ publish / <span lang="pa">ਮਨਜ਼ੂਰੀ ≠ ਪ੍ਰਕਾਸ਼ਨ</span>.</strong>
Approving records your decision on this device only; nothing is published or
edited: <code>publication_allowed=false</code> always.
<span lang="pa">ਮਨਜ਼ੂਰੀ ਸਿਰਫ਼ ਇਸ ਡਿਵਾਈਸ 'ਤੇ ਫ਼ੈਸਲਾ ਦਰਜ ਕਰਦੀ ਹੈ।</span>
Works offline. / <span lang="pa">ਆਫ਼ਲਾਈਨ ਕੰਮ ਕਰਦਾ ਹੈ।</span></p></header>
<main>
<section aria-labelledby="q-h"><h2 id="q-h">Review queue / <span lang="pa">ਸਮੀਖਿਆ ਕਤਾਰ</span></h2>
<label for="f-queue">Queue (urgent first) / <span lang="pa">ਕਤਾਰ (ਪਹਿਲਾਂ ਜ਼ਰੂਰੀ)</span></label>
<select id="f-queue"><option value="">All queues / ਸਾਰੀਆਂ ਕਤਾਰਾਂ</option>
<option value="urgent">Urgent: contradicted + outdated / ਜ਼ਰੂਰੀ</option>
<option value="awaiting">Awaiting, by chapter / ਉਡੀਕ ਵਿੱਚ</option>
<option value="partial">Partially supported / ਅੰਸ਼ਕ ਸਮਰਥਿਤ</option>
<option value="supported">Supported / ਸਮਰਥਿਤ</option></select>
<label for="f-chapter">Chapter / <span lang="pa">ਅਧਿਆਇ</span></label>
<select id="f-chapter"><option value="">All / ਸਾਰੇ</option></select>
<label for="f-search">Search / <span lang="pa">ਖੋਜੋ</span></label>
<input id="f-search" type="search" autocomplete="off">
<div class="actions">
<button type="button" id="export-json">Export decisions JSON / JSON ਨਿਰਯਾਤ</button>
<button type="button" id="export-csv">Export decisions CSV / CSV ਨਿਰਯਾਤ</button>
<label for="import-file" style="font-weight:600">Import decisions / ਫ਼ੈਸਲੇ ਆਯਾਤ</label>
<input id="import-file" type="file" accept="application/json,.json">
</div>
<p class="status" id="list-status" role="status" aria-live="polite"></p>
<div id="claim-list" aria-label="Claims / ਦਾਅਵੇ"></div></section>
<section id="detail" class="card" aria-labelledby="detail-h" hidden>
<h2 id="detail-h" tabindex="-1">Claim detail / <span lang="pa">ਦਾਅਵੇ ਦਾ ਵੇਰਵਾ</span></h2>
<div id="detail-body"></div>
<h3>Your decision / <span lang="pa">ਤੁਹਾਡਾ ਫ਼ੈਸਲਾ</span></h3>
<label for="reviewer">Reviewer name / <span lang="pa">ਸਮੀਖਿਅਕ ਦਾ ਨਾਂ</span> *</label>
<input id="reviewer" type="text" autocomplete="name" maxlength="80" placeholder="e.g. Babbu / Sim">
<label for="note">Note / <span lang="pa">ਨੋਟ</span> <span class="muted">(required to reject or request evidence)</span></label>
<textarea id="note" maxlength="2000"></textarea>
<div class="actions">
<button type="button" class="primary" data-action="approve">Approve / <span lang="pa">ਮਨਜ਼ੂਰ ਕਰੋ</span></button>
<button type="button" data-action="reject">Reject / <span lang="pa">ਰੱਦ ਕਰੋ</span></button>
<button type="button" data-action="request-evidence">Request evidence / <span lang="pa">ਸਬੂਤ ਮੰਗੋ</span></button>
</div><p class="status" id="decision-status" role="status" aria-live="polite"></p>
</section></main>
<script>
"use strict";
const DATA = __DATA_JSON__;
const CLAIMS = DATA.claims;
const KEY = "lexagent-review-sprint06-decisions";
let currentClaimId = null;
function el(tag, text, cls){const n=document.createElement(tag);if(text!=null)n.textContent=String(text);if(cls)n.className=cls;return n;}
function decisions(){try{return JSON.parse(localStorage.getItem(KEY))||[];}catch(e){return[];}}
function saveDecisions(d){localStorage.setItem(KEY, JSON.stringify(d));}
function latest(id){const d=decisions().filter(x=>x.claim_id===id);return d.length?d[d.length-1]:null;}
function download(name, text, type){
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([text],{type:type}));
  a.download=name;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),4000);
}
function section(parent,en,pa,text){parent.append(el("h3",en+" / "+pa),el("p",text||"—"));}
function renderList(){
  const q=document.getElementById("f-queue").value;
  const ch=document.getElementById("f-chapter").value;
  const term=document.getElementById("f-search").value.trim().toLowerCase();
  const list=document.getElementById("claim-list");list.replaceChildren();
  let shown=0;
  for(const c of CLAIMS){
    if(q&&c.queue!==q)continue;
    if(ch&&String(c.chapter)!==ch)continue;
    if(term&&!(c.claim_id+" "+c.original_claim+" "+(c.discrepancy||"")).toLowerCase().includes(term))continue;
    shown++;
    const btn=el("button",null,"claim");btn.type="button";
    const last=latest(c.claim_id);
    btn.append(el("span",c.claim_id+" — "+c.original_claim),
      el("span",c.queue+" · Chapter "+c.chapter+" · "+c.classification+" · "+
        (last?last.action:"unreviewed / ਬਿਨਾਂ ਸਮੀਖਿਆ")+" · publication_allowed=false","meta"));
    btn.addEventListener("click",()=>showClaim(c.claim_id));
    list.append(btn);
  }
  document.getElementById("list-status").textContent=
    shown+" claim(s) / ਦਾਅਵੇ · "+decisions().length+" decision(s) stored on device";
}
function showClaim(id){
  const c=CLAIMS.find(x=>x.claim_id===id);if(!c)return;
  currentClaimId=id;
  const body=document.getElementById("detail-body");body.replaceChildren();
  body.append(el("p",c.claim_id+" · "+c.queue+" · Chapter "+c.chapter+" · "+
    c.classification+" · "+(c.evidence_tier||"")+" · publication_allowed=false","muted"));
  section(body,"What this means","ਇਸ ਦਾ ਮਤਲਬ ਕੀ ਹੈ",(c.explanation_en||"")+" "+(c.explanation_pa||""));
  const compare=el("div",null,"compare");
  const o=el("section");o.append(el("h3","Original / ਮੂਲ ਪਾਠ"),el("p",c.original_claim||"—"));
  const n=el("section");n.append(el("h3","Proposed corrected / ਪ੍ਰਸਤਾਵਿਤ ਸੁਧਾਰਿਆ ਪਾਠ"),el("p",c.proposed_correction||"—"));
  compare.append(o,n);body.append(compare);
  section(body,"Paragraph / provision","ਪੈਰਾ / ਧਾਰਾ",
    [c.paragraph,c.source_file,"line "+(c.line_number??"—")].filter(Boolean).join(" · "));
  body.append(el("h3","Primary evidence / ਮੁੱਢਲਾ ਸਬੂਤ"));
  const ul=el("ul");
  for(const s of c.primary_evidence||[]){
    const li=el("li");
    li.append(el("strong",s.identity||"Evidence / ਸਬੂਤ"));
    li.append(el("span"," ("+(s.authority||"")+") — anchor / ਹਵਾਲਾ: "+(s.anchor||"—")));
    if(s.excerpt)li.append(el("div",s.excerpt));
    if(s.publisher)li.append(el("div",s.publisher,"muted"));
    if(s.url&&/^https?:\/\//i.test(s.url)){
      const a=el("a",s.url);a.href=s.url;a.rel="noopener noreferrer";a.target="_blank";li.append(a);
    }else if(s.url){li.append(el("div",s.url));}
    ul.append(li);
  }
  if(!ul.children.length)ul.append(el("li","None located / ਕੋਈ ਨਹੀਂ ਮਿਲਿਆ"));
  body.append(ul);
  section(body,"Discrepancy","ਫ਼ਰਕ",c.discrepancy);
  body.append(el("h3","Your decisions on this device / ਇਸ ਡਿਵਾਈਸ 'ਤੇ ਤੁਹਾਡੇ ਫ਼ੈਸਲੇ"));
  const hist=el("ul");
  for(const d of decisions().filter(x=>x.claim_id===id))
    hist.append(el("li",d.created_at+" — "+d.action+" by "+d.reviewer+": "+d.note));
  if(!hist.children.length)hist.append(el("li","No decisions yet / ਅਜੇ ਕੋਈ ਫ਼ੈਸਲਾ ਨਹੀਂ"));
  body.append(hist);
  document.getElementById("detail").hidden=false;
  document.getElementById("detail-h").focus();
}
function decide(action){
  const status=document.getElementById("decision-status");
  const reviewer=document.getElementById("reviewer").value.trim();
  const note=document.getElementById("note").value.trim();
  if(!currentClaimId){status.textContent="Select a claim first / ਪਹਿਲਾਂ ਦਾਅਵਾ ਚੁਣੋ";return;}
  if(!reviewer){status.textContent="Reviewer name required / ਸਮੀਖਿਅਕ ਦਾ ਨਾਂ ਲਾਜ਼ਮੀ ਹੈ";return;}
  if((action==="reject"||action==="request-evidence")&&!note){
    status.textContent="Note required / ਨੋਟ ਲਾਜ਼ਮੀ ਹੈ";return;}
  const all=decisions();
  all.push({claim_id:currentClaimId,action:action,reviewer:reviewer,note:note,
            created_at:new Date().toISOString(),publication_allowed:false});
  saveDecisions(all);
  status.textContent="Recorded on device / ਦਰਜ ਹੋਇਆ: "+action+" · publication_allowed=false";
  showClaim(currentClaimId);renderList();
}
document.getElementById("export-json").addEventListener("click",()=>{
  download("lexagent-review-decisions-sprint06.json",JSON.stringify(
    {exported_at:new Date().toISOString(),publication_allowed:false,
     approve_is_not_publish:true,decisions:decisions()},null,2),
    "application/json");
});
document.getElementById("export-csv").addEventListener("click",()=>{
  const csvCell=v=>{let s=String(v??"");if(/^\s*[=+\-@]/.test(s)||/^[\t\r]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"';};
  const esc=csvCell;  // CSV formula-injection guard (Sprint10 Lane D, closes P2-3 residual)
  const rows=[["claim_id","action","reviewer","note","created_at","publication_allowed"].join(",")];
  for(const d of decisions())rows.push([d.claim_id,d.action,d.reviewer,d.note,d.created_at,"false"].map(esc).join(","));
  download("lexagent-review-decisions-sprint06.csv",rows.join("\n"),"text/csv");
});
document.getElementById("import-file").addEventListener("change",async(ev)=>{
  const f=ev.target.files[0];if(!f)return;
  try{
    const parsed=JSON.parse(await f.text());
    const incoming=Array.isArray(parsed)?parsed:(parsed.decisions||[]);
    const valid=incoming.filter(d=>d&&d.claim_id&&
      ["approve","reject","request-evidence"].includes(d.action));
    saveDecisions(decisions().concat(valid.map(d=>({...d,publication_allowed:false}))));
    renderList();
    document.getElementById("list-status").textContent=
      "Imported "+valid.length+" decision(s) / ਆਯਾਤ ਹੋਏ";
  }catch(e){document.getElementById("list-status").textContent="Import error: "+e.message;}
});
const chapterSelect=document.getElementById("f-chapter");
for(const ch of [...new Set(CLAIMS.map(c=>String(c.chapter)))].sort()){
  const o=el("option",ch);o.value=ch;chapterSelect.append(o);
}
for(const id of ["f-queue","f-chapter"])
  document.getElementById(id).addEventListener("change",renderList);
let timer=null;
document.getElementById("f-search").addEventListener("input",()=>{
  clearTimeout(timer);timer=setTimeout(renderList,250);});
for(const btn of document.querySelectorAll("[data-action]"))
  btn.addEventListener("click",()=>decide(btn.dataset.action));
renderList();
</script></body></html>
"""


def package_payload(claims: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    items = prioritized(claims if claims is not None else load_review_claims())
    for item in items:
        item["publication_allowed"] = False
    return {
        "generated_at": utc_now_iso(),
        "dataset": "pilot500-review-sprint06-offline",
        "publication_allowed": False,
        "approve_is_not_publish": True,
        "queues": queue_summary(items),
        "total": len(items),
        "claims": items,
    }


def render_standalone_html(payload: Dict[str, Any]) -> str:
    # Escape <, >, & so claim text can never break out of the script block.
    embedded = (json.dumps(payload, ensure_ascii=False)
                .replace("<", "\\u003c").replace(">", "\\u003e")
                .replace("&", "\\u0026"))
    page = _TEMPLATE.replace("__DATA_JSON__", embedded)
    assert "__CSRF" not in page and "csrf-token" not in page  # no secrets
    return page


def build_package(out_path: Path | str = DEFAULT_OUT,
                  claims: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Write the offline zip; return path/size/counts. Deterministic entries."""
    payload = package_payload(claims)
    files = {
        "index.html": render_standalone_html(payload),
        "review-data.json": json.dumps(payload, ensure_ascii=False, indent=2),
        "README.md": README,
    }
    out = Path(out_path).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in files.items():
            info = zipfile.ZipInfo(name, date_time=(2027, 1, 2, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, text.encode("utf-8"))
    return {"path": str(out), "size_bytes": out.stat().st_size,
            "total": payload["total"], "queues": payload["queues"],
            "files": sorted(files), "publication_allowed": False}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lexagent.review_package_sprint06",
        description="Build the offline iPhone review package (approve != "
                    "publish; publication_allowed=false; no secrets).")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    result = build_package(args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
