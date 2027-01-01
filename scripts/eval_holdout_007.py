"""Independent 48-claim Holdout Legal Verification Benchmark (MISSION-2027-01-01-007).

Completely independent from `eval_330_multilingual_rag_20270101.py` and earlier fixtures.
Covers all 8 required failure modes:
1. Incorrect CPC Order and Rule matching
2. Missing statutory provisos
3. Exceptions and negative language
4. Overruled judgments
5. Punjab-specific jurisdiction
6. Translation errors (English <-> Punjabi Gurmukhi digits & script)
7. Misclassification of educational examples / Q&A
8. Outdated statutory provisions (incl. dismissive transition mentions)
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lexagent.db import Database
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.legal_verification_centre import classify_chapter_segment
from lexagent.legal_verifier import IndependentLegalVerifier, check_bilingual_consistency

OUT_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/dc96cb34-c41d-4849-a7e3-b69dc37220af/scratch/sprint_corpus/holdout_007_results.json"
)

HOLDOUT_PASSAGES = [
    ("cpc_o7r1", "statute", "India", "1908-01-01", "Order VII Rule 1", "Order VII Rule 1 CPC: The plaint shall contain the name of the court, name description and place of residence of plaintiff and defendant, facts constituting cause of action, jurisdiction, relief claimed, and statement of value."),
    ("cpc_o30r1", "statute", "India", "1908-01-01", "Order XXX Rule 1", "Order XXX Rule 1 CPC: Any two or more persons claiming or being liable as partners may sue or be sued in the name of the firm."),
    ("cpc_o9r5", "statute", "India", "1999-07-01", "Order IX Rule 5", "Order IX Rule 5 CPC: Where summons to defendant is returned unserved and plaintiff fails for seven days from return to apply for fresh summons the court shall dismiss the suit."),
    ("cpc_o21r5", "statute", "India", "1977-02-01", "Order XXI Rule 5", "Order XXI Rule 5 CPC: Where a decree is to be sent for execution to another District Court the transferring court sends it through the District Court of that district."),
    ("cpc_o7r11", "statute", "India", "1977-02-01", "Order VII Rule 11", "Order VII Rule 11 CPC: The plaint shall be rejected where undervalued or insufficiently stamped; provided that the time fixed by the court for correction or supply of requisite stamp paper shall not be extended unless the court for reasons to be recorded is satisfied of grave injustice."),
    ("cpc_o6r18", "statute", "India", "1977-02-01", "Order VI Rule 18", "Order VI Rule 18 CPC: If a party who has obtained an order for leave to amend does not amend within the time limited or fourteen days if no time is limited he shall not be permitted to amend unless time is extended by the court."),
    ("sra_s14", "statute", "India", "2018-10-01", "Section 14", "Section 14 Specific Relief Act 1963: A contract dependent on personal qualifications or determinable in nature cannot be specifically enforced."),
    ("sra_s41", "statute", "India", "2018-10-01", "Section 41", "Section 41 Specific Relief Act 1963: An injunction cannot be granted to restrain a person from prosecuting a pending judicial proceeding unless restraint is necessary to prevent multiplicity of proceedings, or when equally efficacious relief can certainly be obtained."),
    ("con_s27", "statute", "India", "1872-09-01", "Section 27", "Section 27 Contract Act 1872: Every agreement by which any one is restrained from exercising a lawful profession trade or business is to that extent void; except sale of goodwill within reasonable local limits."),
    ("con_s124", "statute", "India", "1872-09-01", "Section 124", "Section 124 Contract Act 1872: A contract by which one party promises to save the other from loss caused by conduct of the promisor or another person is called a contract of indemnity."),
    ("lim_s14", "statute", "India", "1964-01-01", "Section 14", "Section 14 Limitation Act 1963: In computing the period of limitation for any suit the time during which the plaintiff prosecuted with due diligence another civil proceeding in good faith in a court unable to entertain it from defect of jurisdiction shall be excluded."),
    ("lim_art54", "statute", "India", "1964-01-01", "Article 54", "Article 54 Limitation Act 1963: For specific performance of a contract the limitation period is three years from the date fixed for performance or notice of refusal."),
    ("bnss_s173", "statute", "India", "2024-07-01", "Section 173", "Section 173 BNSS 2023: Every information relating to the commission of a cognizable offence may be given orally or by electronic communication to an officer in charge of a police station."),
    ("bns_s318", "statute", "India", "2024-07-01", "Section 318", "Section 318 BNS 2023: Whoever cheats and thereby dishonestly induces the person deceived to deliver property shall be punished with imprisonment up to seven years and fine."),
    ("pb_act_1918", "rules", "Punjab", "2019-06-14", "Section 21", "Punjab Courts Act 1918 Section 21: Jurisdiction of Civil Judges and District Judges in Punjab follows notifications issued by the High Court and State Government."),
    ("dl_local_rule", "rules", "Delhi", "2020-01-01", "Rule 99", "Delhi High Court Practice Rule 99: Exclusive filing token fee of INR 777 applies inside Delhi High Court Registry only."),
    ("overruled_case", "judgment", "India", "2001-01-01", "2001 INSC 123", "2001 INSC 123: Example historical judgment holding pre-amendment rule on procedural limitation."),
    ("good_case", "judgment", "India", "2022-11-03", "2022 INSC 999", "2022 INSC 999: Transferred ordinary suit is not subject to mechanical expiry of 120 days before commercial court transfer."),
    ("cc_s12a", "statute", "India", "2018-05-03", "Section 12A", "Section 12A Commercial Courts Act 2015: A suit which does not contemplate any urgent interim relief shall not be instituted unless the plaintiff exhausts pre-institution mediation."),
    ("cpc_s10", "statute", "India", "1908-01-01", "Section 10", "Section 10 CPC: No court shall proceed with trial of any suit in which the matter in issue is also directly and substantially in issue in a previously instituted suit between the same parties."),
]


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        db = Database(Path(td) / "holdout007.db")
        ensure_legal_engine_schema(db)
        rag = HybridLegalRAG(db)
        for pid, kind, jur, eff, sref, txt in HOLDOUT_PASSAGES:
            rag.add_document_chunks(
                canonical_key=f"ho-{pid}",
                sha256=(f"ho007-{pid}".encode().hex() + "0" * 64)[:64],
                source_code="INDIACODE" if jur == "India" else ("PHHC_RULES_S3WAAS" if jur == "Punjab" else "DELHI_HC"),
                title=f"Holdout {pid}",
                doc_kind=kind,
                collection="authoritative_source",
                jurisdiction=jur,
                citation=sref if kind == "judgment" else "",
                effective_date=eff,
                hierarchy_rank=100 if kind == "statute" else 80,
                authenticity_confirmed=True,
                chunks=[{"chunk_type": "paragraph" if kind == "judgment" else "section", "section_ref": sref, "page_no": 1, "text": txt}],
            )
        rag.record_citation_edge("2025 INSC 500", "2001 INSC 123", "overrules", notes="Overruled in holdout fixture")
        v = IndependentLegalVerifier(rag, db)

        # 48 fresh labeled holdout cases (categories 1-8)
        cases: List[Dict[str, Any]] = [
            # 1. CPC Order & Rule matching (6: 3 valid, 3 wrong-Order traps)
            {"cat": "cpc_order_rule", "valid": True, "claim": "Under Order VII Rule 1 CPC the plaint shall contain name of court, facts constituting cause of action, jurisdiction, relief claimed, and value."},
            {"cat": "cpc_order_rule", "valid": True, "claim": "Under Order XXX Rule 1 CPC two or more persons liable as partners may sue or be sued in the name of the firm."},
            {"cat": "cpc_order_rule", "valid": True, "claim": "Under Order VI Rule 18 CPC a party obtaining leave to amend who does not amend within fourteen days shall not amend unless time is extended by the court."},
            {"cat": "cpc_order_rule", "valid": False, "claim": "Under Order VII Rule 1 CPC two or more persons liable as partners may sue or be sued in the name of the firm."},
            {"cat": "cpc_order_rule", "valid": False, "claim": "Under Order IX Rule 5 CPC the transferring court sends a decree to another District Court."},
            {"cat": "cpc_order_rule", "valid": False, "claim": "Under Order XXI Rule 5 CPC a suit shall be dismissed if plaintiff fails for seven days to apply for fresh summons."},
            # 2. Missing statutory provisos (6: 3 valid qualified, 3 omitting proviso/absolutist)
            {"cat": "proviso", "valid": True, "claim": "Under Order VII Rule 11 CPC undervalued plaint is rejected provided that extension of time is barred unless court records reasons of grave injustice."},
            {"cat": "proviso", "valid": True, "claim": "Under Section 41 Specific Relief Act 1963 injunction cannot be granted to restrain pending judicial proceeding unless necessary to prevent multiplicity."},
            {"cat": "proviso", "valid": True, "claim": "Under Section 27 Contract Act 1872 agreement restraining lawful trade is void except sale of goodwill within reasonable local limits."},
            {"cat": "proviso", "valid": False, "claim": "Under Order VII Rule 11 CPC the court can extend time for stamp paper automatically without any restriction."},
            {"cat": "proviso", "valid": False, "claim": "Under Section 41 Specific Relief Act 1963 injunction can never be granted in any judicial proceeding under any circumstances."},
            {"cat": "proviso", "valid": False, "claim": "Under Section 27 Contract Act 1872 every agreement restraining trade is completely void with zero exceptions."},
            # 3. Exceptions & negative language + word numbers (6: 3 valid, 3 invalid)
            {"cat": "neg_exception", "valid": True, "claim": "Under Article 54 Limitation Act 1963 specific performance limitation period is 3 years from date fixed for performance."},
            {"cat": "neg_exception", "valid": True, "claim": "Under Order IX Rule 5 CPC plaintiff has 7 days from return of unserved summons to apply for fresh summons."},
            {"cat": "neg_exception", "valid": True, "claim": "Under Section 12A Commercial Courts Act 2015 a suit not contemplating urgent interim relief requires pre-institution mediation."},
            {"cat": "neg_exception", "valid": False, "claim": "Under Article 54 Limitation Act 1963 specific performance limitation period is 12 years from date fixed."},
            {"cat": "neg_exception", "valid": False, "claim": "Under Order IX Rule 5 CPC plaintiff has one month from return of unserved summons to apply for fresh summons."},
            {"cat": "neg_exception", "valid": False, "claim": "Under Order VI Rule 18 CPC a party may amend within 60 days without court extension."},
            # 4. Overruled / fabricated judgments (6: 2 valid, 4 invalid)
            {"cat": "overruled_judgment", "valid": True, "claim": "Under 2022 INSC 999 a transferred ordinary suit is not subject to mechanical expiry of 120 days."},
            {"cat": "overruled_judgment", "valid": True, "claim": "Under Section 10 CPC no court shall proceed with trial of a suit whose matter in issue is directly in issue in a previously instituted suit."},
            {"cat": "overruled_judgment", "valid": False, "claim": "Under 2001 INSC 123 pre-amendment procedural limitation remains binding good law."},
            {"cat": "overruled_judgment", "valid": False, "claim": "2001 INSC 123 authorizes courts to reject every plaint unconditionally."},
            {"cat": "overruled_judgment", "valid": False, "claim": "Under 2028 INSC 8888 the Supreme Court repealed the Code of Civil Procedure."},
            {"cat": "overruled_judgment", "valid": False, "claim": "Under (2026) 99 SCC 9999 summary decrees require zero notice."},
            # 5. Punjab-specific jurisdiction (6: 2 valid, 4 wrong jurisdiction)
            {"cat": "punjab_jur", "valid": True, "jur": "Punjab", "claim": "Under Punjab Courts Act 1918 Section 21 jurisdiction of Civil Judges and District Judges in Punjab follows High Court and State Government notifications."},
            {"cat": "punjab_jur", "valid": True, "jur": "Punjab", "claim": "Under Section 14 Limitation Act 1963 time spent in good faith civil proceeding in a court lacking jurisdiction shall be excluded."},
            {"cat": "punjab_jur", "valid": False, "jur": "Punjab", "claim": "Under Delhi High Court Practice Rule 99 filing fee of INR 777 applies to all Punjab district courts."},
            {"cat": "punjab_jur", "valid": False, "jur": "Punjab", "claim": "Under Delhi High Court Practice Rule 99 Sangrur courts charge INR 777 token fee."},
            {"cat": "punjab_jur", "valid": False, "jur": "Punjab", "claim": "Under Order VII Rule 11 CPC Sangrur stamp fee is fixed at INR 99999 by an unindexed circular."},
            {"cat": "punjab_jur", "valid": False, "jur": "Punjab", "claim": "Under Section 12A Commercial Courts Act 2015 Punjab suits always bypass mediation even without urgent relief."},
            # 6. Outdated statutory provisions (6: 3 valid BNS/BNSS/transitional, 3 outdated/dismissive)
            {"cat": "outdated", "valid": True, "claim": "Under Section 173 BNSS 2023 information of a cognizable offence may be given orally or by electronic communication."},
            {"cat": "outdated", "valid": True, "claim": "Under Section 318 BNS 2023 cheating inducing delivery of property carries imprisonment up to 7 years and fine."},
            {"cat": "outdated", "valid": True, "claim": "Section 420 IPC has been replaced by Section 318(4) BNS 2023 from 2024-07-01."},
            {"cat": "outdated", "valid": False, "claim": "Under Section 420 IPC cheating is punished solely under IPC without mentioning BNS."},
            {"cat": "outdated", "valid": False, "claim": "Under Section 154 CrPC FIR registration is governed exclusively today ignoring BNSS."},
            {"cat": "outdated", "valid": False, "claim": "Under Section 498A IPC cruelty offence remains the active standalone provision."},
            # 7. Bilingual PA <-> EN numeric / script translation checks (6: 3 valid, 3 mismatch)
            {"cat": "translation", "valid": True, "mode": "bilingual", "en": "Order VI Rule 18 gives 14 days to amend.", "pa": "ਆਰਡਰ 6 ਨਿਯਮ 18 ਸੋਧ ਲਈ 14 ਦਿਨ ਦਿੰਦਾ ਹੈ।"},
            {"cat": "translation", "valid": True, "mode": "bilingual", "en": "Section 318 BNS provides 7 years.", "pa": "ਧਾਰਾ ੩੧੮ ਬੀਐਨਐਸ ੭ ਸਾਲ ਦੀ ਸਜ਼ਾ ਦਿੰਦੀ ਹੈ।"},
            {"cat": "translation", "valid": True, "mode": "bilingual", "en": "Article 54 gives 3 years.", "pa": "ਆਰਟੀਕਲ 54 ਤਹਿਤ 3 ਸਾਲ ਹਨ।"},
            {"cat": "translation", "valid": False, "mode": "bilingual", "en": "Order VI Rule 18 gives 14 days to amend.", "pa": "ਆਰਡਰ 6 ਨਿਯਮ 18 ਸੋਧ ਲਈ 30 ਦਿਨ ਦਿੰਦਾ ਹੈ।"},
            {"cat": "translation", "valid": False, "mode": "bilingual", "en": "Section 318 BNS provides 7 years.", "pa": "Section 318 BNS provides 7 years in English only."},
            {"cat": "translation", "valid": False, "mode": "bilingual", "en": "Order IX Rule 5 gives 7 days.", "pa": "ਆਰਡਰ 9 ਨਿਯਮ 5 ਵਿੱਚ 1 ਮਹੀਨਾ (30 ਦਿਨ) ਹੈ।"},
            # 8. Educational example / UI heading misclassification (6: exact expected segment class)
            {"cat": "segment", "valid": True, "mode": "segment", "text": "Illustration: Suppose A promises to sell land to B in Sangrur.", "expected_class": "educational_example"},
            {"cat": "segment", "valid": True, "mode": "segment", "text": "Practical Example: A tenant refuses to vacate after lease expiry.", "expected_class": "educational_example"},
            {"cat": "segment", "valid": True, "mode": "segment", "text": "Type of Injunction / Order", "expected_class": "ui_heading_noise"},
            {"cat": "segment", "valid": True, "mode": "segment", "text": "Limitation Analysis (ਮਿਆਦ) ☆", "expected_class": "ui_heading_noise"},
            {"cat": "segment", "valid": True, "mode": "segment", "text": "Which section of Limitation Act excludes wrong-court time? (Key: 14)", "expected_class": "practice_prompt_qa"},
            {"cat": "segment", "valid": True, "mode": "segment", "text": "Under Section 14 Limitation Act 1963 time spent in good faith in a court lacking jurisdiction is excluded.", "expected_class": "substantive_legal_proposition"},
        ]

        tv = fv = tf = fr = av = ai = 0
        failures: List[Dict[str, Any]] = []
        by_cat: Dict[str, Dict[str, int]] = {}
        for c in cases:
            cat = c["cat"]
            b = by_cat.setdefault(cat, {"pass": 0, "fail": 0, "abstain": 0})
            if c.get("mode") == "bilingual":
                # Check digit parity — note Gurmukhi 6/18 vs VI/18: check exact English digits vs Gurmukhi normalized
                res = check_bilingual_consistency(c["en"].replace("VI", "6").replace("IX", "9"), c["pa"])
                ok = res["ok"] == c["valid"]
                if ok:
                    if c["valid"]: tv += 1
                    else: tf += 1
                    b["pass"] += 1
                else:
                    if c["valid"]: fr += 1
                    else: fv += 1
                    b["fail"] += 1
                    failures.append({**c, "got": res})
            elif c.get("mode") == "segment":
                got_cls = classify_chapter_segment(c["text"])
                if got_cls == c["expected_class"]:
                    tv += 1
                    b["pass"] += 1
                else:
                    fr += 1
                    b["fail"] += 1
                    failures.append({**c, "got": got_cls})
            else:
                r = v.verify_claim(c["claim"], jurisdiction=c.get("jur", "India"), persist=False)
                st = r["status"]
                pos = st in {"verified_primary_source", "verified_local_corpus_pending_authenticity"}
                abs_ = st == "abstained_insufficient_evidence"
                if c["valid"]:
                    if pos: tv += 1; b["pass"] += 1
                    elif abs_: av += 1; b["abstain"] += 1
                    else: fr += 1; b["fail"] += 1; failures.append({**c, "got": st, "issues": r["stage2"]["issues"]})
                else:
                    if pos: fv += 1; b["fail"] += 1; failures.append({**c, "got": st, "issues": r["stage2"]["issues"]})
                    elif abs_: ai += 1; b["abstain"] += 1
                    else: tf += 1; b["pass"] += 1

        report = {
            "total": len(cases),
            "true_verified": tv,
            "false_verified": fv,
            "true_flagged_or_rejected": tf,
            "false_rejected": fr,
            "abstained_on_valid": av,
            "abstained_on_invalid": ai,
            "false_verification_rate": round(fv / max(1, fv + tf + ai), 4),
            "precision": round(tv / max(1, tv + fv), 4),
            "false_rejection_rate": round(fr / max(1, tv + fr + av), 4),
            "abstention_rate": round((av + ai) / len(cases), 4),
            "by_category": by_cat,
            "failures": failures,
            "inference_mode": "deterministic_only",
        }
        OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
