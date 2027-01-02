"""Isolated, deterministic Civil Academy review worker; never uses production runtime.

Reuse LexVerify's pinned input/audit and official PDF capture and LexAgent's
existing blind verification bridge. Only an explicit private state directory
may be written. A completed task is a processed review, not verified law.
"""
from __future__ import annotations
import argparse
import asyncio
import fcntl
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from datetime import date

from lexagent.db import Database
from lexagent.legal_agent_bridge import run_coordinated_claim_verification
from lexagent.legal_rag import HybridLegalRAG
from lexagent.legal_verifier import IndependentLegalVerifier

REPOSITORY = "ishadarinag3-png/Consolidated-civil-law-website"
CHAPTERS = {80,86,87,89,90,93,95}
MARKER = "isolated-civil-review-v1"
MAX_STEPS = 30

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def load_units(input_dir, data_dir, *, all_units=False):
    from lexverify.engine import audit
    data = Path(data_dir)
    manifest = read_json(data / "pilot_inputs.json")
    if manifest.get("repository") != REPOSITORY:
        raise ValueError("Wrong repository: Civil-only worker")
    if {e["chapter"] for e in manifest["chapters"]} != CHAPTERS:
        raise ValueError("Unexpected pilot chapters")
    commits = {e["source_commit"] for e in manifest["chapters"]}
    if len(commits) != 1 or any(len(c)!=40 or any(x not in "0123456789abcdef" for x in c) for c in commits):
        raise ValueError("Pilot must be pinned to one commit")
    for e in manifest["chapters"]:
        if e["source_path"] != f"civil-practice/drive-review/chapter-{e['chapter']}.html":
            raise ValueError("Unexpected source path")
    chapters = audit(input_dir, manifest, read_json(data/"evidence_seeds.json"),
                     read_json(data/"source_registry.json")["hosts"])
    units = [(c,u) for c in chapters for u in c["units"]
             if all_units or u["observations"]]
    return commits.pop(), sum(len(c["units"]) for c in chapters), units

def state_lock(state_dir):
    """Require a dedicated directory. Refuse existing non-worker stores."""
    p=Path(state_dir).expanduser().resolve()
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    if p.stat().st_uid != os.getuid() or p.stat().st_mode & 0o077:
        raise ValueError("State must be owner-only (chmod 700)")
    marker=p/"worker-scope"
    if marker.exists():
        if marker.read_text() != MARKER: raise ValueError("Wrong state scope")
    else:
        if any(p.iterdir()): raise ValueError("Refuse existing non-worker directory")
        marker.write_text(MARKER)
    lock=(p/"worker.lock").open("a")
    try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError("Worker already running") from None
    return p,lock

def discover_sources(state):
    """Bounded public court discovery; never infer identity or authenticate from a URL."""
    from lexverify.sources import PORTALS, JUDGMENT_HOSTS, fetch, discover, capture_pdf
    outcomes=[]
    captured=0
    for name in ("SCI","PHHC"):
        try:
            url,kind,raw=fetch(PORTALS[name],JUDGMENT_HOSTS,max_bytes=2*1024*1024,timeout=8)
            if kind not in {"text/html","application/xhtml+xml"}:
                raise ValueError("Expected court listing")
            body=raw.decode("utf-8",errors="replace")
            if "captcha" in body.lower() and not discover(body,url,limit=1):
                outcomes.append({"portal":name,"status":"ACCESS_CHALLENGE","leads":[]})
                continue
            leads=discover(body,url,limit=10)
            receipts=[]
            for lead in leads:
                if captured>=3: break
                captured+=1
                try:
                    receipt=capture_pdf(lead["url"],JUDGMENT_HOSTS,state/"pdf-cache")
                    receipts.append({**receipt,"status":"BYTES_CAPTURED_IDENTITY_PENDING"})
                except Exception as exc:
                    receipts.append({"url":lead["url"],"status":"CAPTURE_BLOCKED","error_type":type(exc).__name__})
            outcomes.append({"portal":name,"status":"DISCOVERY_COMPLETED","leads":leads,"captures":receipts})
        except Exception as exc:
            outcomes.append({"portal":name,"status":"DISCOVERY_BLOCKED","error_type":type(exc).__name__})
    return outcomes

async def run(input_dir,data_dir,state_dir,*,limit=MAX_STEPS,all_units=False,as_of=None,discover_live=False):
    if not 1<=limit<=MAX_STEPS: raise ValueError("Bounded batch required")
    as_of = date.fromisoformat(as_of or date.today().isoformat()).isoformat()
    commit,total,units=load_units(input_dir,data_dir,all_units=all_units)
    p,lock=state_lock(state_dir)
    try:
        db=Database(p/"civil-review.sqlite3")
        if db.get_control_mode()["mode"]!="running":
            return {"status":"paused","publication_allowed":False,"model_calls":0}
        db.execute("CREATE TABLE IF NOT EXISTS civil_review_jobs (job_key TEXT PRIMARY KEY, source_commit TEXT NOT NULL, chapter INT NOT NULL, state TEXT NOT NULL, receipt_json TEXT NOT NULL DEFAULT '{}')")
        # Optional bounded public official-source requests; no credentials or model calls.
        discoveries=discover_sources(p) if discover_live else []
        verifier=IndependentLegalVerifier(HybridLegalRAG(db),db)
        processed=0
        counts=Counter()
        for c,u in units:
            # Stable across timer invocations; requeue when evidence changes,
            # not merely when the calendar advances. The receipt stores review date.
            evidence_digest=hashlib.sha256(json.dumps(u["observations"],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            key=hashlib.sha256(f"{commit}:{u['id']}:{evidence_digest}".encode()).hexdigest()
            found=db.query_one("SELECT state FROM civil_review_jobs WHERE job_key=?",(key,))
            if found:
                counts["previous_"+found["state"]]+=1
                # Never rerun an interrupted item silently; possible prior partial side effects.
                continue
            if processed>=limit or db.get_control_mode()["mode"]!="running": break
            db.execute("INSERT INTO civil_review_jobs(job_key,source_commit,chapter,state) VALUES(?,?,?,'running')",(key,commit,c["chapter"]))
            try:
                r=await run_coordinated_claim_verification(db,verifier,
                    claim_text=u["text"],category="procedural_rule",jurisdiction="Punjab",
                    as_of_date=as_of,repo=REPOSITORY,file_path=c["source_path"],
                    chapter_id=str(c["chapter"]),section_id=key,task_id="civil_"+key)
                # Evidence seeds supplied by LexVerify are search observations,
                # never promote them into authenticated primary-source corpus.
                receipt={"unit_id":u["id"],"review_as_of":as_of,"review_status":r["status"],
                         "inference_type":r["inference_type"],"claim_id":r["claim_id"],
                         "handoff_count":len(r["handoff_message_ids"]),
                         "source_observations":u["observations"],
                         "human_approval":False,"publication_allowed":False}
                db.execute("UPDATE civil_review_jobs SET state='reviewed',receipt_json=? WHERE job_key=?",
                           (json.dumps(receipt,ensure_ascii=False),key))
                counts[r["status"]]+=1
            except Exception as exc:
                # Fail closed; keep partial handoffs for operator, do not auto-repeat.
                db.execute("UPDATE civil_review_jobs SET state='needs_recovery',receipt_json=? WHERE job_key=?",
                           (json.dumps({"error_type":type(exc).__name__,"publication_allowed":False}),key))
                counts["needs_recovery"]+=1
            processed+=1
        rows=db.query_all("SELECT state,receipt_json FROM civil_review_jobs WHERE source_commit=?",(commit,))
        receipts=[json.loads(x["receipt_json"]) for x in rows if x["state"]=="reviewed"]
        report={"status":"review_batch_finished","source_commit":commit,"as_of":as_of,
                "chapter_count":len(CHAPTERS),"source_units":total,"eligible_units":len(units),
                "processed_this_run":processed,"run_counts":dict(counts),
                "persisted_job_states":dict(Counter(x["state"] for x in rows)),
                "persisted_handoffs":sum(r["handoff_count"] for r in receipts),
                "model_calls":0,"fully_human_verified":0,"publication_allowed":False,
                "audit_chain":db.verify_event_chain(),"discovery":discoveries,
                "scope":"deterministic review; no live model or legal endorsement"}
        tmp=p/"latest-report.tmp"
        tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
        tmp.replace(p/"latest-report.json")
        return report
    finally:
        lock.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",required=True);p.add_argument("--lexverify-data",required=True)
    p.add_argument("--state",required=True);p.add_argument("--limit",type=int,default=MAX_STEPS)
    p.add_argument("--as-of");p.add_argument("--all-units",action="store_true");p.add_argument("--discover",action="store_true")
    a=p.parse_args()
    report=asyncio.run(run(a.input,a.lexverify_data,a.state,limit=a.limit,all_units=a.all_units,as_of=a.as_of,discover_live=a.discover))
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=="__main__":main()
