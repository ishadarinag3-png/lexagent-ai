#!/usr/bin/env python3
"""Offline iPhone review package builder (Sprint08 default, latest-capable).

Default regenerates the committed Sprint08 snapshot; ``snapshot="latest"``
/ ``LEXAGENT_REVIEW_SNAPSHOT=latest`` builds from the highest adjudication
snapshot present (coordinator regenerates the final zip after lanes merge).
Sprint10 Lane D fixes: cumulative evidence anchors across all sprint
fields (Sprint09+ anchors are lists — previously dropped), every draft
correction traceable to named evidence or carrying an explicit
missing-evidence warning, Gate 0 summary generated for the actual snapshot
(no stale Sprint07 head ``bfba072``), dynamic sprint labelling/storage key.
JS esc() escapes quotes, evidence href https-allowlist only; CSV
formula-injection guard. Approve != publish, publication_allowed=false,
Gate 0 OPEN (2/12 met, 3 partial, 7 unmet, Sprint05 pack), Level A 0,
decisions blank, no external calls, loopback/offline only.
"""
from __future__ import annotations
import csv, hashlib, html, io, json, zipfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
BATCH = 25
PA_LABEL = "Muse-drafted PA explanation — pending Sim sign-off (not manuscript text)"
UNC = {
 "contradicted": ("KNOWN ISSUE — primary evidence contradicts text; act first", "ਜਾਣਿਆ ਮਸਲਾ — ਮੁੱਢਲਾ ਸਬੂਤ ਖੰਡਨ ਕਰਦਾ ਹੈ; ਪਹਿਲਾਂ ਕਾਰਵਾਈ ਕਰੋ"),
 "outdated": ("KNOWN ISSUE — law/source moved on", "ਜਾਣਿਆ ਮਸਲਾ — ਕਾਨੂੰਨ/ਸਰੋਤ ਬਦਲ ਗਿਆ"),
 "awaiting-human-review": ("UNVERIFIED — evidence not located; absence is not proof", "ਅਣਜਾਂਚਿਆ — ਸਬੂਤ ਨਹੀਂ ਮਿਲਿਆ; ਅਣਹੋਂਦ ਸਬੂਤ ਨਹੀਂ"),
 "partially-supported": ("PARTIAL — anchor match only; proposition not fully verified", "ਅੰਸ਼ਕ — ਸਿਰਫ਼ ਐਂਕਰ ਮੇਲ; ਪੂਰੀ ਤਸਦੀਕ ਨਹੀਂ"),
 "supported": ("SUPPORTED — still not Level A, not publishable", "ਸਮਰਥਿਤ — ਫਿਰ ਵੀ Level A ਨਹੀਂ, ਪ੍ਰਕਾਸ਼ਨ ਯੋਗ ਨਹੀਂ"),
}

def latest_snapshot():
    """Highest data/pilot500_sprintNN/adjudication_sprintNN.json present.

    Sprint09 Lane D: coordinator can regenerate the final package after the
    legal lane lands Sprint09 data with no code change; until then this
    resolves to Sprint08 exactly as before. Returns (sprint_no, adj_path,
    corrections_path_or_None)."""
    import re
    best = None
    for path in sorted(list(ROOT.glob("data/pilot500_sprint*/adjudication_sprint*.json")) + list(ROOT.glob("data/sprint*_legal/adjudication_sprint*.json"))):
        m = re.search(r"adjudication_sprint(\d+)\.json$", path.name)
        if m and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), path)
    if best is None:
        raise FileNotFoundError("no pilot500 adjudication snapshot found")
    n, adj_path = best
    corr_path = adj_path.parent / f"corrections_status_sprint{n:02d}.json"
    return n, adj_path, corr_path if corr_path.exists() else None


MISSING_EVIDENCE_WARNING = (
    "MISSING-EVIDENCE WARNING: this draft correction has no traceable "
    "primary-evidence anchor in the snapshot; do not approve it without "
    "locating primary evidence first. / ਸਬੂਤ ਗੁੰਮ ਚੇਤਾਵਨੀ — ਮੁੱਢਲਾ ਸਬੂਤ "
    "ਲੱਭੇ ਬਿਨਾਂ ਮਨਜ਼ੂਰ ਨਾ ਕਰੋ। (PA Muse-drafted, pending Sim sign-off)")
GATE0_CRITERIA = "2/12 met, 3 partial, 7 unmet (Sprint05 compliance pack)"

def normalize_anchors(claim: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Cumulative anchors: fields are per-sprint deltas, dict or list."""
    out, seen = [], set()
    for field in sorted(k for k in claim if k.startswith("evidence_anchor")):
        raw = claim.get(field)
        entries = raw if isinstance(raw, list) else [raw] if isinstance(raw, dict) else []
        for e in entries:
            if not isinstance(e, dict) or not e:
                continue
            item = {"identity": e.get("identity") or e.get("source_id") or "primary anchor",
                    "source_id": e.get("source_id") or "",
                    "anchor": e.get("anchor") or e.get("provision") or ", ".join(e.get("anchors") or []),
                    "url": e.get("url") or "", "excerpt": e.get("excerpt") or "",
                    "retrieval_date": e.get("retrieval_date") or "",
                    "excerpt_sha256": e.get("excerpt_sha256") or {},
                    "recorded_in": field}
            key = (item["identity"], item["anchor"], item["url"])
            if key not in seen:
                seen.add(key); out.append(item)
    return out

def gate0_summary(sprint: int, source: str) -> str:
    """Gate 0 summary generated for this snapshot (no stale head/sprint)."""
    return f"""# Gate 0 — owner summary / ਮਾਲਕ ਸੰਖੇਪ (Sprint{sprint:02d} package)

Snapshot source `{source}` · **Gate 0 OPEN** ({GATE0_CRITERIA}) · Level A 0 · `publication_allowed=false` · **approve != publish**

Gate 0 is the legal-permission gate. It is OPEN: we may study and review
offline, but we may not bulk-ingest, publish, or sell using official texts
until counsel answers Q01-Q14 and any needed written permissions are
actually received. Five permission letters are drafted and UNSENT
(`docs/gate0-compliance-sprint05/`) — sending needs counsel approval first,
then Babbu's separate written approval. Silence from any authority is not
permission. Approving a claim in this package records a human review
decision only: approve != publish, publication_allowed=false. Draft
corrections without a traceable primary-evidence anchor carry a
MISSING-EVIDENCE WARNING and must not be approved until evidence is located.

Gate 0 ਕਾਨੂੰਨੀ ਇਜਾਜ਼ਤ ਵਾਲਾ ਦਰਵਾਜ਼ਾ ਹੈ। ਇਹ ਅਜੇ ਖੁੱਲ੍ਹਾ (OPEN) ਹੈ: ਅਸੀਂ ਆਫਲਾਈਨ
ਪੜ੍ਹ ਅਤੇ ਸਮੀਖਿਆ ਕਰ ਸਕਦੇ ਹਾਂ, ਪਰ ਸਰਕਾਰੀ ਪਾਠਾਂ ਨੂੰ ਵੱਡੀ ਮਾਤਰਾ ਵਿੱਚ ਲੈਣਾ,
ਪ੍ਰਕਾਸ਼ਿਤ ਕਰਨਾ ਜਾਂ ਵੇਚਣਾ ਅਜੇ ਮਨ੍ਹਾ ਹੈ, ਜਦੋਂ ਤੱਕ counsel Q01-Q14 ਦਾ ਜਵਾਬ
ਨਾ ਦੇਵੇ ਅਤੇ ਲੋੜੀਂਦੀਆਂ ਲਿਖਤੀ ਇਜਾਜ਼ਤਾਂ ਅਸਲ ਵਿੱਚ ਨਾ ਮਿਲਣ। ਮਨਜ਼ੂਰੀ ਸਿਰਫ਼
ਮਨੁੱਖੀ ਸਮੀਖਿਆ ਦਾ ਫ਼ੈਸਲਾ ਦਰਜ ਕਰਦੀ ਹੈ: ਮਨਜ਼ੂਰੀ ≠ ਪ੍ਰਕਾਸ਼ਨ।

_{PA_LABEL}_
"""

def load_items(snapshot: str = "sprint08") -> List[Dict[str, Any]]:
    # Default stays Sprint08 (committed snapshot + its tests); coordinator
    # regenerates final with snapshot="latest" / LEXAGENT_REVIEW_SNAPSHOT=latest
    # once the legal lane's latest data is final.
    import os
    if snapshot == "latest" or os.environ.get("LEXAGENT_REVIEW_SNAPSHOT") == "latest":
        n, adj_path, corr_path = latest_snapshot()
    else:
        n = 8
        adj_path = ROOT/"data/pilot500_sprint08/adjudication_sprint08.json"
        corr_path = ROOT/"data/pilot500_sprint08/corrections_status_sprint08.json"
    adj = json.loads(adj_path.read_text(encoding="utf-8"))
    _corr_doc = json.loads(corr_path.read_text(encoding="utf-8")) if corr_path else {}
    corr = {c["claim_id"]: c for c in _corr_doc.get("corrections", []) + _corr_doc.get("new_draft_corrections", [])}
    items = []
    for c in adj["claims"]:
        cls = c.get(f"classification_sprint{n:02d}") or c.get("classification_sprint08") or c["classification"]
        ev = normalize_anchors(c)
        co = corr.get(c["claim_id"])
        correction = (co or {}).get(f"draft_correction_sprint{n:02d}") or (co or {}).get("draft_correction_sprint08") or c.get("draft_correction_or_null") or ""
        linked = [e["identity"] for e in ev]
        unc_en, unc_pa = UNC[cls]
        items.append({
            "claim_id": c["claim_id"], "chapter": c["chapter"], "language": c["language"],
            "classification": cls, "uncertainty_en": unc_en, "uncertainty_pa": unc_pa,
            "original_text": c["verbatim_text"], "source_file": c["source_file"],
            "line_number": c["line_number"], "primary_evidence": ev,
            "evidence_gap": "" if ev else "No primary evidence located — request-evidence is a valid decision.",
            "rationale": c.get(f"reason_sprint{n:02d}") or c.get("reason_sprint08") or "",
            "proposed_correction": correction,
            "correction_traceability": (("evidence-linked: " + "; ".join(linked)) if linked
                                        else MISSING_EVIDENCE_WARNING) if correction else "",
            "missing_evidence_warning": MISSING_EVIDENCE_WARNING if correction and not linked else "",
            "correction_verdict_sprint08": (co or {}).get(f"sprint{n:02d}_verdict") or (co or {}).get("sprint08_verdict") or "",
            "explanation_en": unc_en + ". Human decision required; approve records review only.",
            "explanation_pa": unc_pa + "। ਮਨੁੱਖੀ ਫ਼ੈਸਲਾ ਲੋੜੀਂਦਾ ਹੈ; ਮਨਜ਼ੂਰੀ ਸਿਰਫ਼ ਸਮੀਖਿਆ ਦਰਜ ਕਰਦੀ ਹੈ।",
            "explanation_pa_source": PA_LABEL,
            "decision": "", "reviewer": "", "decision_note": "", "decision_date": "",
            "publication_allowed": False, "approve_is_not_publish": True})
    def rank(it):
        if it["classification"] in ("contradicted", "outdated"): return (0, it["chapter"], it["claim_id"])
        if it["proposed_correction"]: return (1, it["chapter"], it["claim_id"])
        return ({"awaiting-human-review":2,"partially-supported":3,"supported":4}[it["classification"]], it["chapter"], it["claim_id"])
    items.sort(key=rank)
    for i, it in enumerate(items, 1): it["position"] = i
    return items

def _csv_safe(v: Any) -> str:
    s = str(v if v is not None else "")
    return "'" + s if s.lstrip()[:1] in ("=", "+", "-", "@") or s[:1] in ("\t", "\r") else s

FIELDS = ("batch_id","position","claim_id","chapter","language","classification","original_text",
          "evidence_identity","evidence_anchor","evidence_url","evidence_gap","proposed_correction",
          "correction_verdict_sprint08","correction_traceability","missing_evidence_warning",
          "explanation_en","explanation_pa","decision","reviewer",
          "decision_note","decision_date","publication_allowed")

def batch_csv(batch_id: str, items: List[Dict[str, Any]]) -> str:
    buf = io.StringIO(); w = csv.DictWriter(buf, fieldnames=FIELDS); w.writeheader()
    for it in items:
        evs = it["primary_evidence"]
        w.writerow({f: _csv_safe({"batch_id":batch_id,
            "evidence_identity":"; ".join(e.get("identity","") for e in evs),
            "evidence_anchor":"; ".join(e.get("anchor","") for e in evs),
            "evidence_url":"; ".join(e.get("url","") for e in evs),
            "publication_allowed":"false"}.get(f, it.get(f,""))) for f in FIELDS})
    return buf.getvalue()

def render_html(payload: Dict[str, Any]) -> str:
    sprint = int(payload.get("sprint", 8))
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LexAgent review Sprint{sprint:02d}</title><style>
*{{box-sizing:border-box}}body{{font-family:system-ui,sans-serif;margin:0;padding:1rem;line-height:1.6;font-size:18px;overflow-wrap:break-word}}
body.large{{font-size:22px}}article{{border:1px solid #888;border-radius:.6rem;padding:1rem;margin:1rem 0}}
button,select,input,textarea{{font:inherit;padding:.5rem;margin:.25rem 0;width:100%}}.orig{{white-space:pre-wrap;background:rgba(127,127,127,.12);padding:.6rem;border-radius:.4rem}}
@media(max-width:375px){{body{{padding:.6rem;font-size:17px}}body.large{{font-size:21px}}}}</style></head><body>
<h1>Human review Sprint{sprint:02d} / ਮਨੁੱਖੀ ਸਮੀਖਿਆ</h1>
<p>{payload['total']} claims · counts {html.escape(str(payload['counts']))}</p>
<p><strong>Approve != publish. publication_allowed=false. Gate 0 OPEN ({GATE0_CRITERIA}), Level A 0.</strong> Offline; decisions on device only.</p>
<button onclick="document.body.classList.toggle('large')">Large font / ਵੱਡਾ ਅੱਖਰ</button>
<button onclick="exportDecisions()">Export decisions JSON</button>
<label>Batch <select id="batch"></select></label><div id="items"></div>
<script>
const DATA={data};const KEY='lexagent-review-sprint{sprint:02d}-decisions';
let decisions=JSON.parse(localStorage.getItem(KEY)||'{{}}');
const sel=document.getElementById('batch');
DATA.batches.forEach(b=>{{let o=document.createElement('option');o.value=b.batch;o.textContent=b.batch_id+' ('+b.size+')';sel.appendChild(o);}});
function esc(s){{return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}}
function safeUrl(u){{return /^https:\\/\\//i.test(u||'')?u:'';}}
function render(){{let b=DATA.batches[Number(sel.value)-1];
document.getElementById('items').innerHTML=b.items.map(it=>{{let d=decisions[it.claim_id]||{{}};
let ev=it.primary_evidence.length?it.primary_evidence.map(e=>{{let u=safeUrl(e.url);
return '<li>'+esc(e.identity)+(e.anchor?' — <strong>'+esc(e.anchor)+'</strong>':'')+(u?' <a href="'+esc(u)+'" rel="noopener noreferrer">evidence</a>':'')+'</li>';}}).join(''):'<li>'+esc(it.evidence_gap)+'</li>';
return '<article><p><strong>#'+it.position+' '+esc(it.claim_id)+' Ch'+esc(it.chapter)+' '+esc(it.classification)+'</strong></p>'+
'<p>'+esc(it.uncertainty_en)+'<br>'+esc(it.uncertainty_pa)+'</p><h3>Original</h3><p class="orig">'+esc(it.original_text)+'</p>'+
'<h3>Evidence</h3><ul>'+ev+'</ul>'+(it.proposed_correction?'<h3>Draft correction ('+esc(it.correction_verdict_sprint08)+')</h3><p class="orig">'+esc(it.proposed_correction)+'</p><p><strong>'+esc(it.correction_traceability||it.missing_evidence_warning||'')+'</strong></p>':'')+
'<p>'+esc(it.explanation_en)+'</p><p>'+esc(it.explanation_pa)+'</p><p><em>'+esc(it.explanation_pa_source)+'</em></p>'+
'<label>Decision <select data-id="'+esc(it.claim_id)+'" class="dec">'+['','approve','reject','request-evidence'].map(v=>'<option value="'+v+'"'+(d.decision===v?' selected':'')+'>'+(v||'blank')+'</option>').join('')+'</select></label>'+
'<label>Reviewer <input data-id="'+esc(it.claim_id)+'" class="rev" value="'+esc(d.reviewer||'')+'"></label>'+
'<label>Note <textarea data-id="'+esc(it.claim_id)+'" class="note">'+esc(d.decision_note||'')+'</textarea></label>'+
'<p>Approve != publish</p></article>';}}).join('');
document.querySelectorAll('.dec,.rev,.note').forEach(el=>el.addEventListener('change',save));}}
function save(e){{let id=e.target.dataset.id;decisions[id]=decisions[id]||{{}};
decisions[id][e.target.className==='dec'?'decision':e.target.className==='rev'?'reviewer':'decision_note']=e.target.value;
decisions[id].decision_date=new Date().toISOString().slice(0,10);decisions[id].publication_allowed=false;
localStorage.setItem(KEY,JSON.stringify(decisions));}}
function exportDecisions(){{let a=document.createElement('a');
a.href=URL.createObjectURL(new Blob([JSON.stringify({{publication_allowed:false,decisions}},null,2)],{{type:'application/json'}}));
a.download='lexagent-decisions-sprint{sprint:02d}.json';a.click();}}
sel.addEventListener('change',render);render();
</script></body></html>"""

def build(out_zip: Path, data_dir: Path, snapshot: str = "sprint08") -> Dict[str, Any]:
    items = load_items(snapshot)
    counts: Dict[str, int] = {}
    for it in items: counts[it["classification"]] = counts.get(it["classification"], 0) + 1
    batches = []
    for s in range(0, len(items), BATCH):
        chunk = items[s:s+BATCH]; n = len(batches)+1
        batches.append({"batch": n, "batch_id": f"batch-{n:02d}", "size": len(chunk),
                        "claim_ids": [i["claim_id"] for i in chunk], "items": chunk})
    import os
    if snapshot == "latest" or os.environ.get("LEXAGENT_REVIEW_SNAPSHOT") == "latest":
        n, adj_path, _ = latest_snapshot()
    else:
        n, adj_path = 8, ROOT/"data/pilot500_sprint08/adjudication_sprint08.json"
    corr_items = [i for i in items if i["proposed_correction"]]
    payload = {"dataset":f"pilot500-review-sprint{n:02d}","sprint":n,
               "snapshot_date":"2027-01-02",
               "source":str(adj_path.relative_to(ROOT)),"total":len(items),
               "counts":counts,"corrections":len(corr_items),
               "corrections_evidence_linked":sum(1 for i in corr_items if not i["missing_evidence_warning"]),
               "corrections_missing_evidence":sum(1 for i in corr_items if i["missing_evidence_warning"]),
               "gate0_status":"OPEN","gate0_criteria":GATE0_CRITERIA,
               "level_a":0,"publication_allowed":False,
               "approve_is_not_publish":True,"batches":batches}
    gate0 = gate0_summary(n, payload["source"])
    files: Dict[str, str] = {"index.html": render_html(payload),
        "review-data.json": json.dumps(payload, ensure_ascii=False, indent=1),
        "gate0-summary.md": gate0,
        "README.md": f"# Sprint{n:02d} review package (offline iPhone)\n\n{len(items)} claims, current Sprint{n:02d} classifications, {payload['corrections']} draft corrections ({payload['corrections_evidence_linked']} evidence-linked, {payload['corrections_missing_evidence']} with MISSING-EVIDENCE WARNING). Approve != publish; publication_allowed=false; Gate 0 OPEN ({GATE0_CRITERIA}); Level A 0. Open index.html offline.\n"}
    for b in batches:
        files[f"batches/{b['batch_id']}.json"] = json.dumps(b, ensure_ascii=False, indent=1)
        files[f"batches/{b['batch_id']}.csv"] = batch_csv(b["batch_id"], b["items"])
    files["decisions-template.csv"] = batch_csv("all", items)
    manifest = {k: payload[k] for k in ("dataset","sprint","snapshot_date","source","total","counts","corrections","corrections_evidence_linked","corrections_missing_evidence","gate0_status","gate0_criteria","level_a","publication_allowed","approve_is_not_publish")}
    manifest["file_sha256"] = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in sorted(files.items())}
    files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=1)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items(): z.writestr(name, text)
    manifest["zip_bytes"] = out_zip.stat().st_size
    manifest["zip_sha256"] = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest

if __name__ == "__main__":
    import os
    if os.environ.get("LEXAGENT_REVIEW_SNAPSHOT") == "latest":
        _n, _, _ = latest_snapshot()
        m = build(Path.home()/f"workspace/your_files/lexagent-review-package-sprint{_n:02d}.zip",
                  ROOT/f"data/review_sprint{_n:02d}", snapshot="latest")
    else:
        m = build(Path.home()/"workspace/your_files/lexagent-review-package-sprint08.zip", ROOT/"data/review_sprint08")
    print(json.dumps({k:m[k] for k in ("dataset","total","counts","corrections","corrections_missing_evidence","zip_bytes","zip_sha256")}))
