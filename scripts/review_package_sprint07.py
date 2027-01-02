#!/usr/bin/env python3
"""Sprint07 offline human-review package builder (Lane E).

Reads the Sprint06 Pilot-500 review dataset read-only (via
lexagent.review_dashboard.load_review_claims, which is NOT modified) and
builds a standalone offline zip for iPhone review:

  index.html            standalone, data embedded, no external calls
  batches/batch-NN.json / .csv   prioritized batches of 25
  review-data.json      full snapshot
  decisions-template.csv  blank decision fields for all 500
  gate0-summary.md/.html  owner-friendly Gate 0 summary (EN + PA)
  manifest.json, README.md

Invariants: strict Rs0, no network, no live API, approve != publish,
publication_allowed=false everywhere, Gate 0 OPEN, no approval fabricated
(all decision fields blank), permission drafts UNSENT.
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lexagent.review_dashboard import load_review_claims, queue_summary  # noqa: E402

BATCH_SIZE = 25
SNAPSHOT_DATE = "2027-01-02"
SNAPSHOT_HEAD = "bfba072"
BRANCH = "feat/agentic-hybrid-graphrag-integration"
PA_LABEL = "Muse-drafted PA explanation — pending Sim sign-off (not manuscript text)"
PA_MANUSCRIPT_LABEL = "Original manuscript text is Punjabi (Gurmukhi), shown verbatim above"

UNCERTAINTY = {
    "contradicted": ("KNOWN ISSUE — primary evidence contradicts text; act first",
                     "ਜਾਣਿਆ ਮਸਲਾ — ਮੁੱਢਲਾ ਸਬੂਤ ਪਾਠ ਦਾ ਖੰਡਨ ਕਰਦਾ ਹੈ; ਪਹਿਲਾਂ ਕਾਰਵਾਈ ਕਰੋ"),
    "outdated": ("KNOWN ISSUE — law/source moved on; stale if taught as current",
                 "ਜਾਣਿਆ ਮਸਲਾ — ਕਾਨੂੰਨ/ਸਰੋਤ ਬਦਲ ਗਿਆ; ਪੁਰਾਣਾ ਪਾਠ ਮੌਜੂਦਾ ਵਜੋਂ ਨਾ ਪੜ੍ਹਾਓ"),
    "awaiting-human-review": ("UNVERIFIED — not yet adjudicated; absence of evidence is not proof",
                              "ਅਣਜਾਂਚਿਆ — ਅਜੇ ਫ਼ੈਸਲਾ ਨਹੀਂ ਹੋਇਆ; ਸਬੂਤ ਦੀ ਅਣਹੋਂਦ ਸਬੂਤ ਨਹੀਂ"),
    "partially-supported": ("PARTIAL — some limbs supported, others not; decide limb by limb",
                            "ਅੰਸ਼ਕ — ਕੁਝ ਹਿੱਸੇ ਸਮਰਥਿਤ, ਕੁਝ ਨਹੀਂ; ਹਿੱਸਾ-ਦਰ-ਹਿੱਸਾ ਫ਼ੈਸਲਾ ਕਰੋ"),
    "supported": ("SUPPORTED — primary evidence supports text; still not Level A, still not publishable",
                  "ਸਮਰਥਿਤ — ਮੁੱਢਲਾ ਸਬੂਤ ਪਾਠ ਦਾ ਸਮਰਥਨ ਕਰਦਾ ਹੈ; ਫਿਰ ਵੀ Level A ਨਹੀਂ, ਪ੍ਰਕਾਸ਼ਨ ਯੋਗ ਨਹੀਂ"),
}

# --- Gate 0 owner summary (plain language; facts from Sprint05 compliance
# pack docs/gate0-compliance-sprint05/ and Sprint04 counsel package Q01-Q14).
# PA below is Muse-drafted, pending Sim sign-off. Drafts are UNSENT. ---
GATE0 = {
    "status": "OPEN",
    "criteria": "2/12 met, 3 partial, 7 unmet (Sprint05 compliance pack)",
    "level_a": 0,
    "publication_allowed": False,
    "permission_drafts": [
        {"file": "01-permission-request-india-code-legislative-department.md",
         "to": "India Code / Legislative Department",
         "why_en": "India Code terms allow personal non-commercial use only; commercial reproduction and automated access need prior written permission.",
         "status": "DRAFT — UNSENT"},
        {"file": "02-permission-request-punjab-government.md",
         "to": "Government of Punjab",
         "why_en": "Punjab Govt terms say take permission by mail first; the deciding officer is not named, so counsel must confirm the recipient.",
         "status": "DRAFT — UNSENT"},
        {"file": "03-permission-request-supreme-court-of-india.md",
         "to": "Supreme Court of India",
         "why_en": "SCI material is acknowledgement-conditional with stricter NJDG wording; draft asks permission and clarification for judgment reuse.",
         "status": "DRAFT — UNSENT"},
        {"file": "04-permission-request-punjab-haryana-high-court.md",
         "to": "Punjab & Haryana High Court",
         "why_en": "P&H HC disclaimer is silent on reuse; silence is not permission, so the draft asks the Court directly.",
         "status": "DRAFT — UNSENT"},
        {"file": "05-permission-request-egazette-controller-of-publications.md",
         "to": "eGazette / Controller of Publications",
         "why_en": "eGazette position is mixed (public-domain vs Controller copyright claim); draft asks which parts may be reused and how.",
         "status": "DRAFT — UNSENT"},
    ],
    "counsel_questions": [
        "Q01 Copyright Act s.52(1)(q)(ii): Acts reproduced with commentary — storing, chunking, embedding, RAG display?",
        "Q02 s.52(1)(q)(i): Official Gazette matter other than an Act (notifications/commencement orders)?",
        "Q03 Government-work rights: who owns copyright in India Code / e-Gazette / court texts, for what term?",
        "Q04 Publisher-added matter: headnotes, arrangement, consolidated text — what must be stripped/recreated?",
        "Q05 Translations s.52(1)(r): Punjabi/Hindi translations, incl. AI-assisted human-reviewed?",
        "Q06 AI summaries, embeddings, RAG answers quoting passages — lawful derivatives, incl. paid product?",
        "Q07 India Code terms of use (restrictive; silence/permission position)?",
        "Q08 Court sources SCI / P&H HC / eCourts terms and judgment reuse basis?",
        "Q09 Lawful acquisition channel and per-source rate limits / provenance controls?",
        "Q10 Exact attribution wording per source class, and where it must appear?",
        "Q11 Takedown/correction process, timing, propagation to indexes/caches/embeddings/backups?",
        "Q12 Privacy / DPDP: roles, notice, retention, erasure, breach — judgments, users, queries?",
        "Q13 Authenticity standard before any entry may be labelled official-verified (Level A)?",
        "Q14 Commercial use (incl. practising-advocate professional conduct) + exhaustive Gate 0 closure conditions?",
    ],
    "decisions_owed_en": [
        "Babbu: choose/engage counsel and confirm Q01-Q14 formulation (Sprint04 formulation; original list not in repo).",
        "Counsel: written opinion on Q01-Q14; approve or amend the 5 permission drafts and confirm each addressee/channel.",
        "Babbu (separate written approval, after counsel): whether to send any draft; fill [BRACKET] placeholders; re-verify addresses on official pages.",
        "Babbu + Sim: Gate 0 sign-off criterion (G0-CRIT-12) — only after counsel conditions are met; not now.",
        "Sim: Punjabi language sign-off (this package's new PA is Muse-drafted, pending Sim).",
        "Nobody yet: no bulk ingestion, no publication, no commercial use, no paid licence — Gate 0 OPEN, Level A 0.",
    ],
    "summary_en": (
        "Gate 0 is the legal-permission gate. It is OPEN: we may study and "
        "review offline, but we may not bulk-ingest, publish, or sell using "
        "official texts until counsel answers Q01-Q14 and any needed written "
        "permissions are actually received. Five permission letters are "
        "drafted and UNSENT — sending needs counsel approval first, then "
        "Babbu's separate written approval. Silence from any authority is "
        "not permission. Approving a claim in this package records a human "
        "review decision only: approve != publish, publication_allowed=false."
    ),
    "summary_pa": (
        "Gate 0 ਕਾਨੂੰਨੀ ਇਜਾਜ਼ਤ ਵਾਲਾ ਦਰਵਾਜ਼ਾ ਹੈ। ਇਹ ਅਜੇ ਖੁੱਲ੍ਹਾ (OPEN) ਹੈ: ਅਸੀਂ "
        "ਆਫਲਾਈਨ ਪੜ੍ਹ ਅਤੇ ਸਮੀਖਿਆ ਕਰ ਸਕਦੇ ਹਾਂ, ਪਰ ਸਰਕਾਰੀ ਪਾਠਾਂ ਨੂੰ ਵੱਡੀ ਮਾਤਰਾ ਵਿੱਚ "
        "ਲੈਣਾ, ਪ੍ਰਕਾਸ਼ਿਤ ਕਰਨਾ ਜਾਂ ਵੇਚਣਾ ਅਜੇ ਮਨ੍ਹਾ ਹੈ, ਜਦੋਂ ਤੱਕ ਵਕੀਲ (counsel) "
        "Q01-Q14 ਦਾ ਜਵਾਬ ਨਾ ਦੇਵੇ ਅਤੇ ਲੋੜੀਂਦੀਆਂ ਲਿਖਤੀ ਇਜਾਜ਼ਤਾਂ ਅਸਲ ਵਿੱਚ ਨਾ ਮਿਲਣ। "
        "ਪੰਜ ਇਜਾਜ਼ਤ-ਪੱਤਰ ਖਰੜੇ ਵਜੋਂ ਤਿਆਰ ਹਨ ਅਤੇ ਭੇਜੇ ਨਹੀਂ ਗਏ (UNSENT) — ਭੇਜਣ ਤੋਂ "
        "ਪਹਿਲਾਂ counsel ਦੀ ਮਨਜ਼ੂਰੀ, ਫਿਰ Babbu ਦੀ ਵੱਖਰੀ ਲਿਖਤੀ ਮਨਜ਼ੂਰੀ ਚਾਹੀਦੀ ਹੈ। "
        "ਕਿਸੇ ਅਥਾਰਟੀ ਦੀ ਚੁੱਪ ਇਜਾਜ਼ਤ ਨਹੀਂ ਹੈ। ਇਸ ਪੈਕੇਜ ਵਿੱਚ ਮਨਜ਼ੂਰੀ ਸਿਰਫ਼ ਮਨੁੱਖੀ "
        "ਸਮੀਖਿਆ ਦਾ ਫ਼ੈਸਲਾ ਦਰਜ ਕਰਦੀ ਹੈ: ਮਨਜ਼ੂਰੀ ≠ ਪ੍ਰਕਾਸ਼ਨ, publication_allowed=false।"
    ),
    "summary_pa_label": PA_LABEL,
}


def _tier_rank(claim: Dict[str, Any]) -> int:
    """Sprint07 priority tier: urgent, then any draft correction, then
    awaiting (by chapter), then partial, then supported."""
    cls = str(claim.get("classification") or "")
    if cls in ("contradicted", "outdated"):
        return 0
    if claim.get("proposed_correction"):
        return 1
    return {"awaiting-human-review": 2, "partially-supported": 3,
            "supported": 4}.get(cls, 2)


def prioritize(claims: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    def key(c: Dict[str, Any]) -> tuple:
        cls_rank = {"contradicted": 0, "outdated": 1}.get(
            str(c.get("classification")), 2)
        ch = c.get("chapter")
        return (_tier_rank(c), cls_rank,
                ch if isinstance(ch, int) else 9999,
                str(c.get("claim_id") or ""))
    return sorted(claims, key=key)


def make_item(claim: Dict[str, Any], position: int) -> Dict[str, Any]:
    cls = str(claim.get("classification") or "awaiting-human-review")
    unc_en, unc_pa = UNCERTAINTY.get(cls, UNCERTAINTY["awaiting-human-review"])
    evidence = []
    for ev in claim.get("primary_evidence") or []:
        if isinstance(ev, dict):
            evidence.append({
                "identity": ev.get("identity") or "",
                "anchor": ev.get("anchor") or ev.get("provision") or "",
                "publisher": ev.get("publisher") or "",
                "authority": ev.get("authority") or "",
                "url": ev.get("url") or "",
                "excerpt": ev.get("excerpt") or "",
            })
    if not evidence:  # fall back to anchors so the gap is explicit, not hidden
        for ev in claim.get("evidence_anchors") or []:
            if isinstance(ev, dict):
                evidence.append({"identity": ev.get("identity") or "",
                                 "anchor": ev.get("anchor") or "",
                                 "publisher": "", "authority": ev.get("authority") or "",
                                 "url": "", "excerpt": ""})
    return {
        "position": position,
        "claim_id": claim.get("claim_id"),
        "chapter": claim.get("chapter"),
        "language": claim.get("language"),
        "queue": claim.get("queue"),
        "classification": cls,
        "evidence_tier": claim.get("evidence_tier") or "",
        "uncertainty_label_en": unc_en,
        "uncertainty_label_pa": unc_pa,
        "original_text": claim.get("original_claim") or "",
        "original_is_manuscript_pa": claim.get("language") == "pa",
        "source_file": claim.get("source_file") or "",
        "line_number": claim.get("line_number"),
        "primary_evidence": evidence,
        "evidence_gap": "" if evidence else
            "No primary evidence located in Sprint06 snapshot — request-evidence is a valid decision.",
        "discrepancy_or_rationale": claim.get("discrepancy") or "",
        "proposed_correction": claim.get("proposed_correction") or "",
        "explanation_en": claim.get("explanation_en") or "",
        "explanation_pa": claim.get("explanation_pa") or "",
        "explanation_pa_source": PA_LABEL,
        "manuscript_pa_note": PA_MANUSCRIPT_LABEL if claim.get("language") == "pa" else "",
        # Blank decision fields — no approval is fabricated.
        "decision": "",  # approve | reject | request-evidence
        "reviewer": "",
        "decision_note": "",
        "decision_date": "",
        "publication_allowed": False,
        "approve_is_not_publish": True,
    }


def build_batches(claims: List[Dict[str, Any]],
                  batch_size: int = BATCH_SIZE) -> List[Dict[str, Any]]:
    ordered = prioritize(claims)
    items = [make_item(c, i + 1) for i, c in enumerate(ordered)]
    batches = []
    for start in range(0, len(items), batch_size):
        chunk = items[start:start + batch_size]
        n = len(batches) + 1
        tiers = sorted({_tier_rank(c) for c in ordered[start:start + batch_size]})
        batches.append({
            "batch": n,
            "batch_id": f"batch-{n:02d}",
            "size": len(chunk),
            "positions": f"{chunk[0]['position']}-{chunk[-1]['position']}",
            "priority_tiers": tiers,
            "claim_ids": [i["claim_id"] for i in chunk],
            "items": chunk,
        })
    return batches


_CSV_FIELDS = ("batch_id", "position", "claim_id", "chapter", "language",
               "queue", "classification", "evidence_tier",
               "uncertainty_label_en", "original_text",
               "primary_evidence_identity", "primary_evidence_anchor",
               "primary_evidence_url", "proposed_correction",
               "explanation_en", "explanation_pa", "explanation_pa_source",
               "decision", "reviewer", "decision_note", "decision_date",
               "publication_allowed")


def _csv_safe(v: Any) -> str:
    """Neutralise spreadsheet formula injection (AUDIT P2-3)."""
    s = str(v if v is not None else "")
    return "'" + s if s.lstrip()[:1] in ("=", "+", "-", "@") or s[:1] in ("\t", "\r") else s


def batch_csv(batch: Dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=_CSV_FIELDS, extrasaction="ignore")
    w.writeheader()
    for it in batch["items"]:
        ev = (it["primary_evidence"] or [{}])[0]
        row = {**it, "batch_id": batch["batch_id"],
               "primary_evidence_identity": ev.get("identity", ""),
               "primary_evidence_anchor": ev.get("anchor", ""),
               "primary_evidence_url": ev.get("url", ""),
               "publication_allowed": "false"}
        w.writerow({k: _csv_safe(v) for k, v in row.items()})
    return buf.getvalue()


def gate0_markdown() -> str:
    lines = [
        "# Gate 0 — owner summary / ਮਾਲਕ ਸੰਖੇਪ (Sprint07)",
        "",
        f"Snapshot {SNAPSHOT_DATE} · head `{SNAPSHOT_HEAD}` · branch `{BRANCH}`",
        f"**Gate 0 OPEN** ({GATE0['criteria']}) · Level A 0 · "
        "`publication_allowed=false` · **approve != publish**",
        "",
        "## Plain English", "", GATE0["summary_en"], "",
        "## ਪੰਜਾਬੀ (Gurmukhi)", "", GATE0["summary_pa"], "",
        f"_{PA_LABEL}_", "",
        "## Permission drafts — all UNSENT", "",
    ]
    for d in GATE0["permission_drafts"]:
        lines.append(f"- **{d['to']}** (`{d['file']}`) — {d['status']}. {d['why_en']}")
    lines += ["", "## Counsel questions Q01-Q14 (awaiting counsel opinion)", ""]
    lines += [f"- {q}" for q in GATE0["counsel_questions"]]
    lines += ["", "## Decisions owed", ""]
    lines += [f"- {d}" for d in GATE0["decisions_owed_en"]]
    lines.append("")
    return "\n".join(lines)


def _esc(v: Any) -> str:
    return html.escape(str(v if v is not None else ""), quote=True)


def render_index_html(payload: Dict[str, Any]) -> str:
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LexAgent review Sprint07 / ਸਮੀਖਿਆ</title>
<style>
*{{box-sizing:border-box}} body{{font-family:system-ui,'Noto Sans Gurmukhi',sans-serif;
margin:0;padding:1rem;line-height:1.6;font-size:18px;overflow-wrap:break-word}}
body.large{{font-size:22px}} article{{border:1px solid #888;border-radius:.6rem;
padding:1rem;margin:1rem 0}} button,select,input,textarea{{font:inherit;
padding:.5rem;margin:.25rem 0;width:100%}} .row button{{width:auto}}
.badge{{font-weight:700}} .orig{{white-space:pre-wrap;background:rgba(127,127,127,.12);
padding:.6rem;border-radius:.4rem}} @media (max-width:375px){{body{{padding:.6rem;font-size:17px}}
body.large{{font-size:21px}}}}
</style></head><body>
<h1>Human review — Sprint07 / ਮਨੁੱਖੀ ਸਮੀਖਿਆ</h1>
<p>Snapshot {_esc(payload['snapshot_date'])} · head <code>{_esc(payload['snapshot_head'])}</code>
· {payload['total']} claims in {len(payload['batches'])} batches of {BATCH_SIZE}
· queues: {_esc(', '.join(f"{k} {v}" for k, v in payload['queues'].items()))}</p>
<p><strong>Approve != publish. publication_allowed=false. Gate 0 OPEN, Level A 0.</strong>
Decisions save on this device only (localStorage). Export before clearing browser data.
Evidence links need internet; everything else works offline. No external calls are made by this page.</p>
<p class="row"><button onclick="document.body.classList.toggle('large')">Large font / ਵੱਡਾ ਅੱਖਰ</button>
<button onclick="exportDecisions('json')">Export decisions JSON</button>
<button onclick="exportDecisions('csv')">Export decisions CSV</button></p>
<label>Batch <select id="batch"></select></label>
<div id="gate0"></div><div id="items"></div>
<script>
const DATA={data};
const KEY='lexagent-review-sprint07-decisions';
let decisions=JSON.parse(localStorage.getItem(KEY)||'{{}}');
const sel=document.getElementById('batch');
DATA.batches.forEach(b=>{{let o=document.createElement('option');o.value=b.batch;
o.textContent=b.batch_id+' ('+b.size+' items, positions '+b.positions+')';sel.appendChild(o);}});
function esc(s){{return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}}
function safeUrl(u){{return /^https?:[/][/]/i.test(u||'')?u:'';}}
function csvCell(v){{let s=String(v==null?'':v);if(/^[ ]*[=+@-]/.test(s)||s.charCodeAt(0)===9||s.charCodeAt(0)===13)s="'"+s;return '"'+s.replace(/"/g,'""')+'"';}}
function renderGate0(){{let g=DATA.gate0;document.getElementById('gate0').innerHTML=
'<article><h2>Gate 0 — OPEN</h2><p>'+esc(g.summary_en)+'</p><p>'+esc(g.summary_pa)+'</p><p><em>'+
esc(g.summary_pa_label)+'</em></p><h3>Permission drafts — UNSENT</h3><ul>'+
g.permission_drafts.map(d=>'<li><strong>'+esc(d.to)+'</strong> — '+esc(d.status)+'. '+esc(d.why_en)+'</li>').join('')+
'</ul><h3>Decisions owed</h3><ul>'+g.decisions_owed_en.map(d=>'<li>'+esc(d)+'</li>').join('')+'</ul></article>';}}
function render(){{let b=DATA.batches[Number(sel.value)-1];
document.getElementById('items').innerHTML=b.items.map(it=>{{let d=decisions[it.claim_id]||{{}};
let ev=it.primary_evidence.length?it.primary_evidence.map(e=>'<li>'+esc(e.identity)+
(e.anchor?' — <strong>'+esc(e.anchor)+'</strong>':'')+(e.publisher?' ('+esc(e.publisher)+')':'')+
(safeUrl(e.url)?' <a href="'+esc(safeUrl(e.url))+'" rel="noopener noreferrer">evidence (needs internet)</a>':'')+
(e.excerpt?'<br>'+esc(e.excerpt):'')+'</li>').join(''):'<li>'+esc(it.evidence_gap)+'</li>';
return '<article><p class="badge">#'+it.position+' '+esc(it.claim_id)+' · Ch'+esc(it.chapter)+
' · '+esc(it.classification)+' · '+esc(it.evidence_tier)+'</p><p><strong>'+esc(it.uncertainty_label_en)+
'</strong><br>'+esc(it.uncertainty_label_pa)+'</p><h3>Original text</h3><p class="orig">'+esc(it.original_text)+
'</p>'+(it.manuscript_pa_note?'<p><em>'+esc(it.manuscript_pa_note)+'</em></p>':'')+
'<h3>Primary evidence / anchor</h3><ul>'+ev+'</ul>'+
(it.proposed_correction?'<h3>Proposed correction (draft)</h3><p class="orig">'+esc(it.proposed_correction)+'</p>':'')+
(it.discrepancy_or_rationale?'<p>'+esc(it.discrepancy_or_rationale)+'</p>':'')+
'<p>'+esc(it.explanation_en)+'</p><p>'+esc(it.explanation_pa)+'</p><p><em>'+esc(it.explanation_pa_source)+
'</em></p><label>Decision <select data-id="'+esc(it.claim_id)+'" class="dec">'+
['','approve','reject','request-evidence'].map(v=>'<option value="'+v+'"'+(d.decision===v?' selected':'')+'>'+
(v||'— blank / undecided —')+'</option>').join('')+'</select></label>'+
'<label>Reviewer <input data-id="'+esc(it.claim_id)+'" class="rev" value="'+esc(d.reviewer||'')+'"></label>'+
'<label>Note <textarea data-id="'+esc(it.claim_id)+'" class="note">'+esc(d.decision_note||'')+'</textarea></label>'+
'<p>Approve != publish · publication_allowed=false</p></article>';}}).join('');
document.querySelectorAll('.dec,.rev,.note').forEach(el=>el.addEventListener('change',save));}}
function save(e){{let id=e.target.dataset.id;decisions[id]=decisions[id]||{{}};
let cls=e.target.className;decisions[id][cls==='dec'?'decision':cls==='rev'?'reviewer':'decision_note']=e.target.value;
decisions[id].decision_date=new Date().toISOString().slice(0,10);
decisions[id].publication_allowed=false;localStorage.setItem(KEY,JSON.stringify(decisions));}}
function exportDecisions(fmt){{let rows=Object.entries(decisions).map(([claim_id,d])=>({{claim_id,...d}}));
let body,mime;if(fmt==='json'){{body=JSON.stringify({{snapshot_date:DATA.snapshot_date,
snapshot_head:DATA.snapshot_head,publication_allowed:false,approve_is_not_publish:true,decisions:rows}},null,2);
mime='application/json';}}else{{body='claim_id,decision,reviewer,decision_note,decision_date,publication_allowed\\n'+
rows.map(r=>[r.claim_id,r.decision||'',r.reviewer||'',JSON.stringify(r.decision_note||''),r.decision_date||'','false'].join(',')).join('\\n');
mime='text/csv';}}let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([body],{{type:mime}}));
a.download='lexagent-decisions-sprint07.'+fmt;a.click();}}
sel.addEventListener('change',render);renderGate0();render();
</script></body></html>"""


def build_payload(claims: List[Dict[str, Any]]) -> Dict[str, Any]:
    batches = build_batches(claims)
    return {
        "dataset": "pilot500-review-sprint07",
        "snapshot_date": SNAPSHOT_DATE,
        "snapshot_head": SNAPSHOT_HEAD,
        "branch": BRANCH,
        "note": "Sprint06 Pilot-500 snapshot; Lane B may update counts separately — coordinator may refresh counts in final report.",
        "total": sum(b["size"] for b in batches),
        "batch_size": BATCH_SIZE,
        "queues": queue_summary(claims),
        "gate0_status": "OPEN",
        "level_a": 0,
        "publication_allowed": False,
        "approve_is_not_publish": True,
        "gate0": GATE0,
        "batches": batches,
    }


def build_package(out_zip: Path, data_dir: Path | None = None) -> Dict[str, Any]:
    claims = load_review_claims()
    payload = build_payload(claims)
    manifest = {k: payload[k] for k in
                ("dataset", "snapshot_date", "snapshot_head", "branch",
                 "total", "batch_size", "queues", "gate0_status", "level_a",
                 "publication_allowed", "approve_is_not_publish")}
    manifest["batches"] = [{k: b[k] for k in
                            ("batch", "batch_id", "size", "positions",
                             "priority_tiers", "claim_ids")}
                           for b in payload["batches"]]
    readme = (
        "# LexAgent review package — Sprint07 (offline, iPhone)\n\n"
        f"Snapshot {SNAPSHOT_DATE}, head `{SNAPSHOT_HEAD}`, branch `{BRANCH}`. "
        f"{payload['total']} Pilot-500 claims in {len(payload['batches'])} "
        f"prioritized batches of {BATCH_SIZE}: urgent "
        "(contradicted/outdated) + draft corrections first, then awaiting "
        "by chapter, then partial, then supported.\n\n"
        "Open `index.html` offline (Files app). Pick a batch, decide "
        "approve / reject / request-evidence, export decisions JSON/CSV. "
        "**Approve != publish; publication_allowed=false; Gate 0 OPEN; "
        "Level A 0.** Permission drafts are UNSENT (see gate0-summary.md). "
        "New PA explanations are Muse-drafted, pending Sim sign-off; "
        "manuscript PA originals are shown verbatim. Evidence links need "
        "internet; the package itself makes no external calls. Strict ₹0.\n")
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("index.html", render_index_html(payload))
        z.writestr("review-data.json",
                   json.dumps(payload, ensure_ascii=False, indent=1))
        z.writestr("manifest.json",
                   json.dumps(manifest, ensure_ascii=False, indent=1))
        z.writestr("gate0-summary.md", gate0_markdown())
        z.writestr("README.md", readme)
        all_csv = io.StringIO()
        for b in payload["batches"]:
            z.writestr(f"batches/{b['batch_id']}.json",
                       json.dumps(b, ensure_ascii=False, indent=1))
            z.writestr(f"batches/{b['batch_id']}.csv", batch_csv(b))
        # one blank decisions template across all batches
        rows = [batch_csv(b).splitlines() for b in payload["batches"]]
        all_csv.write(rows[0][0] + "\n")
        for r in rows:
            all_csv.write("\n".join(r[1:]) + "\n")
        z.writestr("decisions-template.csv", all_csv.getvalue())
    if data_dir is not None:
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        (data_dir / "gate0-summary.md").write_text(gate0_markdown(), encoding="utf-8")
    manifest["zip"] = str(out_zip)
    manifest["zip_bytes"] = out_zip.stat().st_size
    return manifest


def main(argv: List[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default=str(
        Path.home() / "workspace/your_files/lexagent-review-package-sprint07.zip"))
    p.add_argument("--data-dir", default=str(ROOT / "data/review_sprint07"))
    args = p.parse_args(argv)
    m = build_package(Path(args.out), Path(args.data_dir))
    print(json.dumps({k: m[k] for k in ("total", "queues", "zip", "zip_bytes")},
                     ensure_ascii=False))
    print(f"batches: {len(m['batches'])} x {BATCH_SIZE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
