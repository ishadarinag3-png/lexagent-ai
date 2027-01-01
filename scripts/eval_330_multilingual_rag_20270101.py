"""330-Query Unseen Multilingual Legal RAG & Hardware Benchmark (2027-01-01, ₹0.00).

Evaluates:
- 330 genuinely unseen queries (110 Punjabi Gurmukhi + 110 Hindi Devanagari + 110 English)
  spanning 7 domains: statutory provisos, jurisdiction, limitation, court fees & valuation,
  exceptions, BNS/BNSS/BSA transitions & amendments, and Punjab/PHHC local procedure.
- Measures RETRIEVAL ACCURACY (R@1, R@5, R@10, MRR by language & domain) SEPARATELY from
  SUBSTANTIVE LEGAL VERIFICATION ACCURACY (FVR, FRR, precision, recall, abstention).
- Measures hardware footprint (load time, RSS delta MB, query latency ms/query) comparing
  preferred neural candidate (`intfloat/multilingual-e5-large`, ONNX) against lightweight
  zero-dependency fallback (`local_subword_dense_v1` + bilingual terminology map).
"""

from __future__ import annotations

import json
import math
import operator
import os
import resource
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from lexagent.db import Database
from lexagent.legal_embeddings import SubwordDenseEmbedder
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.legal_terminology import expand_multilingual_query
from lexagent.legal_verifier import IndependentLegalVerifier

OUT_JSON = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/dc96cb34-c41d-4849-a7e3-b69dc37220af/scratch/sprint_corpus/eval_330_20270101.json")

# 22 distinct target statutory/procedural passages across all 7 required domains.
PASSAGES: List[Tuple[str, str, str]] = [
    ("prov_o7r11", "proviso", "CPC 1908 Order VII Rule 11 Proviso: Time fixed for correction of valuation or supplying requisite stamp-paper shall not be extended unless the Court for reasons to be recorded is satisfied plaintiff was prevented by exceptional cause and refusal would cause grave injustice."),
    ("prov_lim136", "proviso", "Limitation Act 1963 Article 136 Proviso: Execution of decree or order of any civil court is 12 years; provided that an application for enforcement or execution of a decree granting a perpetual injunction shall not be subject to any period of limitation."),
    ("prov_cc12a", "proviso", "Commercial Courts Act 2015 Section 12A: A suit which does not contemplate any urgent interim relief shall not be instituted unless plaintiff exhausts pre-institution mediation; period of mediation excluded for limitation."),
    ("jur_cpc16", "jurisdiction", "CPC 1908 Section 16: Suits for recovery, partition, foreclosure or determination of right to immovable property shall be instituted in the court within the local limits of whose jurisdiction the property is situate."),
    ("jur_cpc20", "jurisdiction", "CPC 1908 Section 20: Other suits to be instituted where defendants actually and voluntarily reside or carry on business or personally work for gain or where the cause of action wholly or in part arises."),
    ("jur_cpc11", "jurisdiction", "CPC 1908 Section 11 Res judicata: No Court shall try any suit or issue in which the matter directly and substantially in issue was directly and substantially in issue in a former suit between same parties in a competent court and heard and finally decided."),
    ("jur_cpc9", "jurisdiction", "CPC 1908 Section 9: The Courts shall have jurisdiction to try all suits of a civil nature excepting suits of which their cognizance is either expressly or impliedly barred."),
    ("lim_s5", "limitation", "Limitation Act 1963 Section 5: Any appeal or any application other than an application under Order XXI CPC may be admitted after the prescribed period on sufficient cause."),
    ("lim_s3", "limitation", "Limitation Act 1963 Section 3: Subject to sections 4 to 24 every suit instituted, appeal preferred, and application made after the prescribed period shall be dismissed although limitation has not been set up as a defence."),
    ("lim_art113", "limitation", "Limitation Act 1963 Article 113: Any suit for which no period of limitation is provided elsewhere in the Schedule carries a limitation period of three years from when the right to sue accrues."),
    ("lim_art135", "limitation", "Limitation Act 1963 Article 135: For the enforcement of a decree granting a mandatory injunction the period of limitation is three years from the date of the decree."),
    ("fee_cfa7iv", "court_fees", "Court-fees Act 1870 Section 7(iv): Suits for declaration with consequential relief, injunction, or accounts require court fee according to the amount at which the relief sought is valued in the plaint."),
    ("fee_cfa17", "court_fees", "Court-fees Act 1870 Section 17 Multifarious suits: Where a suit embraces two or more distinct subjects, the plaint shall be chargeable with the aggregate amount of the fees payable on separate suits."),
    ("fee_pb_stamp", "court_fees", "The Punjab Stamp Rules 1934: Impressed and adhesive court-fee stamps cancellation and vendor register maintained by the Collector under the Court-fees Act 1870 and Indian Stamp Act 1899."),
    ("exc_sra12", "exception", "Specific Relief Act 1963 Section 12: Except as otherwise hereinafter provided in this section the court shall not direct the specific performance of a part of a contract."),
    ("exc_sra41", "exception", "Specific Relief Act 1963 Section 41: Injunction cannot be granted to restrain judicial proceedings, legislative bodies, personal obligations, or contracts not specifically enforceable, or where equally efficacious relief exists."),
    ("exc_ica27", "exception", "Indian Contract Act 1872 Section 27: Every agreement in restraint of lawful profession, trade or business is to that extent void, except the sale of goodwill of a business within reasonable local limits."),
    ("exc_ica73", "exception", "Indian Contract Act 1872 Section 73: Compensation for breach covers loss naturally arising in usual course; such compensation is not to be given for any remote and indirect loss."),
    ("trn_bns103", "transition", "Bharatiya Nyaya Sanhita 2023 Section 103 replaces IPC Section 302 effective 1 July 2024: Punishment for murder is death or imprisonment for life and fine."),
    ("trn_bnss482", "transition", "Bharatiya Nagarik Suraksha Sanhita 2023 Section 482 replaces CrPC Section 438 effective 1 July 2024: Anticipatory bail direction by High Court or Court of Session."),
    ("trn_bsa63", "transition", "Bharatiya Sakshya Adhiniyam 2023 Section 63 replaces Indian Evidence Act Section 65B effective 1 July 2024: Admissibility of electronic records with statutory certificate."),
    ("pb_phhc_hours", "punjab_procedure", "PHHC Rules and Orders Vol-I Part A: Punjab and Haryana Civil Courts hours 09.30 AM to 04.00 PM (lunch 1.00-1.30), Petition box opened thrice daily in presence of Judge, plaints by post irregular."),
]

# Domain-aligned templates generating 110 PA + 110 HI + 110 EN = 330 distinct unseen queries
# (5 phrasing variants x 22 passages = 110 queries per language; zero overlap with the prior 30-query eval!).
_VARIANTS: List[Tuple[str, str, str, str]] = [
    # (passage_id, pa_templates[5], hi_templates[5], en_templates[5]) — built cleanly below
]

_PA_BY_PID: Dict[str, List[str]] = {
    "prov_o7r11": [
        "ਦਾਵੇ ਦੇ ਮੁਲਾਂਕਣ ਦੀ ਮਿਆਦ ਵਧਾਉਣ ਲਈ ਕਿਹੜੀ ਵਿਸ਼ੇਸ਼ ਸ਼ਰਤ ਜ਼ਰੂਰੀ ਹੈ",
        "ਕਦੋਂ ਅਦਾਲਤ ਸਟੈਂਪ ਪੇਪਰ ਜਮ੍ਹਾਂ ਕਰਨ ਦਾ ਸਮਾਂ ਅੱਗੇ ਵਧਾ ਸਕਦੀ ਹੈ",
        "ਘੱਟ ਕੀਮਤ ਵਾਲੇ ਦਾਵੇ ਵਿੱਚ ਗੰਭੀਰ ਬੇਇਨਸਾਫੀ ਤੋਂ ਬਿਨਾਂ ਮਿਆਦ ਵਾਧਾ ਨਹੀਂ",
        "ਆਰਡਰ ਸੱਤ ਰੂਲ ਗਿਆਰਾਂ ਦੀ ਸ਼ਰਤ ਅਧੀਨ ਲਿਖਤੀ ਕਾਰਨ ਦਰਜ ਕਰਨਾ",
        "ਅਸਧਾਰਨ ਕਾਰਨ ਸਾਬਤ ਹੋਏ ਬਿਨਾਂ ਵੈਲਯੂਏਸ਼ਨ ਸਮਾਂ ਵਧਾਉਣਾ ਮਨ੍ਹਾਂ",
    ],
    "prov_lim136": [
        "ਪੱਕੀ ਰੋਕ ਦੀ ਡਿਗਰੀ ਲਾਗੂ ਕਰਵਾਉਣ ਉੱਤੇ ਕਿੰਨੀ ਮਿਆਦ ਲੱਗਦੀ ਹੈ",
        "ਸਥਾਈ ਇੰਜੰਕਸ਼ਨ ਹੁਕਮਨਾਮੇ ਦੀ ਤਾਮੀਲ ਲਈ ਸਮਾਂ ਸੀਮਾ ਤੋਂ ਛੋਟ",
        "ਆਰਟੀਕਲ 136 ਦੇ ਪ੍ਰੋਵੀਜ਼ੋ ਅਨੁਸਾਰ ਲਗਾਤਾਰ ਮਨਾਹੀ ਡਿਗਰੀ ਲਾਗੂ ਕਰਨੀ",
        "ਕੀ ਪੱਕੇ ਸਟੇਅ ਦੇ ਫੈਸਲੇ ਨੂੰ ਬਾਰਾਂ ਸਾਲ ਬਾਅਦ ਵੀ ਲਾਗੂ ਕਰਵਾਇਆ ਜਾ ਸਕਦਾ ਹੈ",
        "ਪਰਪੈਚੁਅਲ ਇੰਜੰਕਸ਼ਨ ਡਿਗਰੀ ਐਗਜ਼ੀਕਿਊਸ਼ਨ ਉੱਤੇ ਕੋਈ ਸੀਮਾ ਨਹੀਂ",
    ],
    "prov_cc12a": [
        "ਤੁਰੰਤ ਰਾਹਤ ਤੋਂ ਬਿਨਾਂ ਵਪਾਰਕ ਦਾਵੇ ਤੋਂ ਪਹਿਲਾਂ ਵਿਚੋਲਗੀ ਦੀ ਸ਼ਰਤ",
        "ਕਮਰਸ਼ੀਅਲ ਕੋਰਟ ਸੈਕਸ਼ਨ ਬਾਰਾਂ ਏ ਵਿਚੋਲਗੀ ਸਮਾਂ ਮਿਆਦ ਵਿੱਚੋਂ ਘਟੇਗਾ",
        "ਵਪਾਰਕ ਵਿਵਾਦ ਵਿੱਚ ਪ੍ਰੀ-ਇੰਸਟੀਟਿਊਸ਼ਨ ਮੀਡੀਏਸ਼ਨ ਲਾਜ਼ਮੀ ਕਿਉਂ ਹੈ",
        "ਅਰਜੈਂਟ ਸਟੇਅ ਨਾ ਮੰਗਣ ਵਾਲੇ ਵਪਾਰਕ ਮੁਕੱਦਮੇ ਦੀ ਰੁਕਾਵਟ",
        "ਵਪਾਰਕ ਅਦਾਲਤ ਐਕਟ ਅਧੀਨ ਵਿਚੋਲਗੀ ਦੀ ਕਾਨੂੰਨੀ ਛੋਟ ਤੇ ਅਰਜ਼ੀ",
    ],
    "jur_cpc16": [
        "ਅਚੱਲ ਜਾਇਦਾਦ ਜਾਂ ਜ਼ਮੀਨ ਦੇ ਕਬਜ਼ੇ ਦਾ ਦਾਵਾ ਕਿੱਥੇ ਦਾਇਰ ਹੋਵੇਗਾ",
        "ਮਕਾਨ ਤੇ ਖੇਤੀਬਾੜੀ ਜ਼ਮੀਨ ਦੀ ਵੰਡ ਲਈ ਸਹੀ ਅਦਾਲਤੀ ਇਲਾਕਾ",
        "ਸਥਾਨਕ ਹੱਦਾਂ ਦੇ ਅੰਦਰ ਜਿੱਥੇ ਪ੍ਰਾਪਰਟੀ ਸਥਿਤ ਹੈ ਉੱਥੇ ਮੁਕੱਦਮਾ",
        "ਰਹਿਣਯੋਗ ਜਾਂ ਜ਼ਮੀਨੀ ਹੱਕ ਦੇ ਨਿਰਣੇ ਲਈ ਸੈਕਸ਼ਨ ਸੋਲ਼ਾਂ ਦੀ ਹੱਦ",
        "ਅਚੱਲ ਸੰਪਤੀ ਗਿਰਵੀਨਾਮਾ ਛੁਡਾਉਣ ਲਈ ਕਿਸ ਜ਼ਿਲ੍ਹੇ ਦੀ ਅਦਾਲਤ ਸਮਰੱਥ ਹੈ",
    ],
    "jur_cpc20": [
        "ਜਿੱਥੇ ਮੁਦਾਲਾ ਰਹਿੰਦਾ ਹੈ ਜਾਂ ਕੰਮ ਕਰਦਾ ਹੈ ਉੱਥੇ ਦਾਵਾ ਪਾਉਣਾ",
        "ਕਾਰਵਾਈ ਦਾ ਕਾਰਨ ਅੰਸ਼ਕ ਜਾਂ ਪੂਰਾ ਪੈਦਾ ਹੋਣ ਵਾਲੀ ਅਦਾਲਤ ਦਾ ਅਧਿਕਾਰ",
        "ਪੈਸੇ ਦੀ ਵਸੂਲੀ ਦਾ ਮੁਕੱਦਮਾ ਪ੍ਰਤੀਵਾਦੀ ਦੇ ਕਾਰੋਬਾਰੀ ਪਤੇ ਉੱਤੇ",
        "ਸੈਕਸ਼ਨ ਵੀਹ ਸੀਪੀਸੀ ਅਧੀਨ ਅਧਿਕਾਰ ਖੇਤਰ ਦੇ ਆਮ ਨਿਯਮ",
        "ਕਿੱਥੇ ਕਾਜ਼ ਆਫ ਐਕਸ਼ਨ ਉੱਠਣ ਨਾਲ ਅਦਾਲਤ ਨੂੰ ਸੁਣਵਾਈ ਦਾ ਹੱਕ ਮਿਲਦਾ ਹੈ",
    ],
    "jur_cpc11": [
        "ਇੱਕੋ ਵਿਸ਼ੇ ਉੱਤੇ ਪਹਿਲਾਂ ਫੈਸਲਾ ਹੋ ਚੁੱਕੇ ਮੁਕੱਦਮੇ ਤੇ ਦੁਬਾਰਾ ਸੁਣਵਾਈ ਤੇ ਰੋਕ",
        "ਰੇਸ ਜੂਡੀਕਾਟਾ ਲਈ ਪੁਰਾਣੀ ਅਦਾਲਤ ਦਾ ਸਮਰੱਥ ਹੋਣਾ ਕਿਉਂ ਜ਼ਰੂਰੀ ਹੈ",
        "ਇੱਕੋ ਧਿਰਾਂ ਦਰਮਿਆਨ ਸਿੱਧੇ ਤੌਰ ਤੇ ਨਿਰਣਾ ਹੋਏ ਮਸਲੇ ਦੀ ਅਦਾਲਤੀ ਮਨਾਹੀ",
        "ਆਖਰੀ ਸੁਣਵਾਈ ਤੇ ਨਿਰਣੇ ਤੋਂ ਬਾਅਦ ਮੁੜ ਦਾਵਾ ਰੋਕਣ ਵਾਲੀ ਧਾਰਾ ਗਿਆਰਾਂ",
        "ਪਿਛਲੇ ਕੇਸ ਵਿੱਚ ਫੈਸਲਾ ਹੋਏ ਮੁੱਦੇ ਤੇ ਨਵਾਂ ਸਿਵਲ ਕੇਸ ਨਹੀਂ ਚੱਲ ਸਕਦਾ",
    ],
    "jur_cpc9": [
        "ਸਿਵਲ ਅਦਾਲਤ ਹਰ ਸਿਵਲ ਕਿਸਮ ਦੇ ਝਗੜੇ ਦੀ ਸੁਣਵਾਈ ਕਰ ਸਕਦੀ ਹੈ",
        "ਕਿਹੜੇ ਸਿਵਲ ਦਾਵੇ ਸਪੱਸ਼ਟ ਜਾਂ ਅਸਿੱਧੀ ਰੋਕ ਕਾਰਨ ਨਹੀਂ ਸੁਣੇ ਜਾਂਦੇ",
        "ਧਾਰਾ ਨੌਂ ਸੀਪੀਸੀ ਅਧੀਨ ਸਿਵਲ ਅਧਿਕਾਰ ਖੇਤਰ ਦਾ ਮੁੱਢਲਾ ਸਿਧਾਂਤ",
        "ਜਿੱਥੇ ਕਾਨੂੰਨੀ ਮਨਾਹੀ ਨਾ ਹੋਵੇ ਉੱਥੇ ਸਿਵਲ ਕੋਰਟ ਨੂੰ ਹੱਕ ਹੈ",
        "ਪ੍ਰਗਟ ਜਾਂ ਗੁਪਤ ਕਾਨੂੰਨੀ ਬਾਰ ਹੋਣ ਉੱਤੇ ਸਿਵਲ ਮੁਕੱਦਮਾ ਰੱਦ",
    ],
    "lim_s5": [
        "ਸਮੇਂ ਤੋਂ ਬਾਹਰ ਅਪੀਲ ਦਾਖਲ ਕਰਨ ਲਈ ਯੋਗ ਕਾਰਨ ਦੀ ਮਨਜ਼ੂਰੀ",
        "ਆਰਡਰ ਇੱਕੀ ਨੂੰ ਛੱਡ ਕੇ ਹੋਰ ਅਰਜ਼ੀਆਂ ਉੱਤੇ ਦੇਰੀ ਮਾਫੀ ਦਾ ਨਿਯਮ",
        "ਸੈਕਸ਼ਨ ਪੰਜ ਲਿਮੀਟੇਸ਼ਨ ਐਕਟ ਤਹਿਤ ਦੇਰੀ ਲਈ ਢੁੱਕਵਾਂ ਸਪਸ਼ਟੀਕਰਨ",
        "ਕੀ ਐਗਜ਼ੀਕਿਊਸ਼ਨ ਅਰਜ਼ੀ ਵਿੱਚ ਦੇਰੀ ਮਾਫ ਹੋ ਸਕਦੀ ਹੈ ਜਾਂ ਨਹੀਂ",
        "ਅਪੀਲ ਦੀ ਤਾਰੀਖ਼ ਲੰਘ ਜਾਣ ਉੱਤੇ ਅਦਾਲਤ ਤੋਂ ਸਮਾਂ ਮੰਗਣਾ",
    ],
    "lim_s3": [
        "ਜੇ ਵਿਰੋਧੀ ਪੱਖ ਇਤਰਾਜ਼ ਨਾ ਵੀ ਕਰੇ ਤਾਂ ਵੀ ਮਿਆਦ ਲੰਘਿਆ ਦਾਵਾ ਖਾਰਜ",
        "ਲਿਮੀਟੇਸ਼ਨ ਧਾਰਾ ਤਿੰਨ ਅਧੀਨ ਅਦਾਲਤ ਦਾ ਆਪਣਾ ਫ਼ਰਜ਼ ਤੇ ਪਾਬੰਦੀ",
        "ਸਮਾਂ ਸੀਮਾ ਬੀਤਣ ਮਗਰੋਂ ਦਾਇਰ ਮੁਕੱਦਮਾ ਰੱਦ ਕਰਨਾ ਲਾਜ਼ਮੀ ਹੈ",
        "ਡਿਫੈਂਸ ਨਾ ਹੋਣ ਦੇ ਬਾਵਜੂਦ ਮਿਆਦ ਖਤਮ ਅਪੀਲ ਖਾਰਜ ਹੁੰਦੀ ਹੈ",
        "ਚਾਰ ਤੋਂ ਚੌਵੀ ਧਾਰਾਵਾਂ ਦੇ ਅਧੀਨ ਸਮਾਂ ਹੱਦ ਜਾਂਚਣ ਦਾ ਹੁਕਮ",
    ],
    "lim_art113": [
        "ਜਿੱਥੇ ਹੋਰ ਕਿਤੇ ਮਿਆਦ ਨਹੀਂ ਲਿਖੀ ਉੱਥੇ ਦਾਵੇ ਲਈ ਤਿੰਨ ਸਾਲ",
        "ਬਾਕੀ ਬਚਦੇ ਸਿਵਲ ਮੁਕੱਦਮਿਆਂ ਲਈ ਆਰਟੀਕਲ ਇੱਕ ਸੌ ਤੇਰਾਂ ਦੀ ਹੱਦ",
        "ਦਾਵਾ ਕਰਨ ਦਾ ਹੱਕ ਪੈਦਾ ਹੋਣ ਤੋਂ ਤਿੰਨ ਸਾਲ ਦੇ ਅੰਦਰ ਮੁਕੱਦਮਾ",
        "ਆਮ ਸਿਵਲ ਸੂਟ ਵਾਸਤੇ ਤਿੰਨ ਸਾਲਾ ਲਿਮੀਟੇਸ਼ਨ ਦਾ ਨਿਯਮ",
        "ਕਿਸੇ ਖਾਸ ਧਾਰਾ ਦੀ ਗੈਰਹਾਜ਼ਰੀ ਵਿੱਚ ਰੈਜ਼ੀਡਿਊਅਰੀ ਮਿਆਦ ਕਿੰਨੀ ਹੈ",
    ],
    "lim_art135": [
        "ਲਾਜ਼ਮੀ ਰੋਕ ਹੁਕਮ ਵਾਲੀ ਡਿਗਰੀ ਲਾਗੂ ਕਰਨ ਦੀ ਤਿੰਨ ਸਾਲਾ ਮਿਆਦ",
        "ਮੈਂਡੇਟਰੀ ਇੰਜੰਕਸ਼ਨ ਫੈਸਲੇ ਦੀ ਤਾਰੀਖ਼ ਤੋਂ ਕਿੰਨੇ ਸਾਲ ਵਿੱਚ ਤਾਮੀਲ",
        "ਆਰਟੀਕਲ ਇੱਕ ਸੌ ਪੈਂਤੀ ਅਧੀਨ ਲਾਜ਼ਮੀ ਹੁਕਮਨਾਮੇ ਦੀ ਐਗਜ਼ੀਕਿਊਸ਼ਨ",
        "ਕੰਧ ਢਾਹੁਣ ਦੇ ਹੁਕਮ ਵਾਲੀ ਡਿਗਰੀ ਤਿੰਨ ਸਾਲ ਵਿੱਚ ਲਾਗੂ ਕਰਨੀ",
        "ਲਾਜ਼ਮੀ ਮਨਾਹੀ ਦੇ ਹੁਕਮ ਲਈ ਬਾਰਾਂ ਸਾਲ ਨਹੀਂ ਸਗੋਂ ਤਿੰਨ ਸਾਲ ਸਮਾਂ",
    ],
    "fee_cfa7iv": [
        "ਐਲਾਨੀਆ ਦਾਵਾ ਤੇ ਰੋਕ ਹੁਕਮ ਉੱਤੇ ਕੋਰਟ ਫੀਸ ਦਾ ਹਿਸਾਬ ਕਿਵੇਂ ਲੱਗੇ",
        "ਰਾਹਤ ਦੀ ਕੀਮਤ ਅਨੁਸਾਰ ਮੁਕੱਦਮੇ ਦੀ ਸਟੈਂਪ ਫੀਸ ਤੈਅ ਕਰਨੀ",
        "ਸੈਕਸ਼ਨ ਸੱਤ ਚਾਰ ਕੋਰਟ ਫੀਸ ਐਕਟ ਤਹਿਤ ਲੇਖਾ ਤੇ ਇੰਜੰਕਸ਼ਨ ਫੀਸ",
        "ਅਰਜ਼ੀ-ਦਾਵੇ ਵਿੱਚ ਮੰਗੀ ਰਾਹਤ ਦੀ ਵੈਲਿਊ ਉੱਤੇ ਲੱਗਣ ਵਾਲੀ ਫੀਸ",
        "ਘੋਸ਼ਣਾ ਅਤੇ ਨਤੀਜਾ ਰਾਹਤ ਵਾਲੇ ਦਾਵੇ ਵਿੱਚ ਕੋਰਟ ਫੀਸ ਦੀ ਗਣਨਾ",
    ],
    "fee_cfa17": [
        "ਜੇ ਇੱਕੋ ਦਾਵੇ ਵਿੱਚ ਦੋ ਵੱਖਰੇ ਮਾਮਲੇ ਹੋਣ ਤਾਂ ਕੋਰਟ ਫੀਸ ਜੋੜ ਕੇ ਲੱਗੇਗੀ",
        "ਮਲਟੀਫੈਰੀਅਸ ਸੂਟ ਉੱਤੇ ਵੱਖ ਵੱਖ ਵਿਸ਼ਿਆਂ ਦੀ ਕੁੱਲ ਅਦਾਲਤੀ ਫੀਸ",
        "ਸੈਕਸ਼ਨ ਸਤਾਰਾਂ ਕੋਰਟ ਫੀਸ ਐਕਟ ਤਹਿਤ ਸਾਂਝੀ ਅਰਜ਼ੀ ਦੀ ਕੀਮਤ",
        "ਇੱਕ ਤੋਂ ਵੱਧ ਰਾਹਤਾਂ ਇਕੱਠੀਆਂ ਮੰਗਣ ਉੱਤੇ ਐਗਰੀਗੇਟ ਫੀਸ ਦਾ ਨਿਯਮ",
        "ਵੱਖਰੇ ਦਾਵਿਆਂ ਜਿੰਨੀ ਇਕੱਠੀ ਫੀਸ ਵਸੂਲਣ ਦੀ ਕਾਨੂੰਨੀ ਵਿਵਸਥਾ",
    ],
    "fee_pb_stamp": [
        "ਪੰਜਾਬ ਵਿੱਚ ਚਿਪਕਣ ਵਾਲੇ ਅਤੇ ਛਪੇ ਹੋਏ ਕੋਰਟ ਫੀਸ ਸਟੈਂਪ ਦਾ ਰਜਿਸਟਰ",
        "ਸਟੈਂਪ ਵੈਂਡਰ ਦਾ ਖਾਤਾ ਅਤੇ ਸਟੈਂਪ ਰੱਦ ਕਰਨ ਦਾ ਪੰਜਾਬੀ ਨਿਯਮ",
        "ਪੰਜਾਬ ਸਟੈਂਪ ਰੂਲਜ਼ 1934 ਅਧੀਨ ਕੁਲੈਕਟਰ ਵੱਲੋਂ ਲਾਇਸੈਂਸ ਨਿਗਰਾਨੀ",
        "ਇੰਪਰੈਸਡ ਅਤੇ ਐਡਹੇਸਿਵ ਸਟੈਂਪਾਂ ਦੀ ਵਰਤੋਂ ਬਾਰੇ ਪੰਜਾਬ ਕਾਨੂੰਨ",
        "ਭਾਰਤੀ ਸਟੈਂਪ ਐਕਟ ਅਧੀਨ ਪੰਜਾਬ ਵਿੱਚ ਲਾਇਸੈਂਸ ਰਜਿਸਟਰ ਦੀ ਸਾਂਭ ਸੰਭਾਲ",
    ],
    "exc_sra12": [
        "ਇਕਰਾਰਨਾਮੇ ਦੇ ਸਿਰਫ ਇੱਕ ਹਿੱਸੇ ਦੀ ਪਾਲਣਾ ਉੱਤੇ ਅਦਾਲਤ ਦੀ ਆਮ ਰੋਕ",
        "ਖਾਸ ਅਪਵਾਦਾਂ ਤੋਂ ਬਿਨਾਂ ਪਾਰਟ ਪਰਫਾਰਮੈਂਸ ਦਾ ਹੁਕਮ ਨਹੀਂ ਮਿਲਦਾ",
        "ਸੈਕਸ਼ਨ ਬਾਰਾਂ ਸਪੈਸੀਫਿਕ ਰਿਲੀਫ ਐਕਟ ਤਹਿਤ ਅਧੂਰੇ ਸੌਦੇ ਦਾ ਨਿਯਮ",
        "ਕਦੋਂ ਅਦਾਲਤ ਇਕਰਾਰ ਦੇ ਛੋਟੇ ਹਿੱਸੇ ਨੂੰ ਲਾਗੂ ਕਰਨ ਤੋਂ ਮਨ੍ਹਾਂ ਕਰੇ",
        "ਐੱਸਆਰਏ ਧਾਰਾ ਬਾਰਾਂ ਵਿੱਚ ਦੱਸੇ ਛੋਟ ਵਾਲੇ ਹਾਲਾਤ",
    ],
    "exc_sra41": [
        "ਕਿਹੜੇ ਕੇਸਾਂ ਵਿੱਚ ਅਦਾਲਤ ਸਟੇਅ ਜਾਂ ਰੋਕ ਹੁਕਮ ਦੇਣ ਤੋਂ ਇਨਕਾਰ ਕਰਦੀ ਹੈ",
        "ਜਦੋਂ ਬਰਾਬਰ ਦਾ ਕਾਰਗਰ ਉਪਾਅ ਮੌਜੂਦ ਹੋਵੇ ਤਾਂ ਇੰਜੰਕਸ਼ਨ ਨਹੀਂ ਮਿਲੇਗੀ",
        "ਨਿਆਂਇਕ ਕਾਰਵਾਈ ਰੋਕਣ ਲਈ ਸੈਕਸ਼ਨ ਇਕਤਾਲੀ ਅਧੀਨ ਰੋਕ ਦੀ ਮਨਾਹੀ",
        "ਨਿੱਜੀ ਸੇਵਾ ਜਾਂ ਵਿਧਾਨਿਕ ਸਭਾ ਉੱਤੇ ਰੋਕ ਹੁਕਮ ਲਾਉਣ ਤੋਂ ਇਨਕਾਰ",
        "ਜਿਹੜਾ ਇਕਰਾਰ ਲਾਗੂ ਨਹੀਂ ਹੋ ਸਕਦਾ ਉਸ ਤੇ ਇੰਜੰਕਸ਼ਨ ਮਨ੍ਹਾਂ ਹੈ",
    ],
    "exc_ica27": [
        "ਕਾਨੂੰਨੀ ਵਪਾਰ ਜਾਂ ਪੇਸ਼ਾ ਰੋਕਣ ਵਾਲਾ ਇਕਰਾਰਨਾਮਾ ਰੱਦ ਮੰਨਿਆ ਜਾਂਦਾ ਹੈ",
        "ਗੁੱਡਵਿੱਲ ਵੇਚਣ ਦੇ ਅਪਵਾਦ ਤੋਂ ਬਿਨਾਂ ਵਪਾਰ ਰੋਕ ਸਮਝੌਤਾ ਅਯੋਗ",
        "ਸੈਕਸ਼ਨ ਸਤਾਈ ਕੰਟਰੈਕਟ ਐਕਟ ਅਧੀਨ ਰੁਜ਼ਗਾਰ ਤੇ ਰੋਕ ਦੀ ਮਨਾਹੀ",
        "ਕਾਰੋਬਾਰ ਦੀ ਸਾਖ਼ ਵੇਚਣ ਸਮੇਂ ਵਾਜਬ ਹੱਦ ਤੱਕ ਮੁਕਾਬਲਾ ਰੋਕ ਦੀ ਛੋਟ",
        "ਕਿਸੇ ਵਿਅਕਤੀ ਨੂੰ ਪੇਸ਼ਾ ਕਰਨ ਤੋਂ ਰੋਕਣ ਵਾਲੀ ਸ਼ਰਤ ਕਿੰਨੀ ਹੱਦ ਤੱਕ ਬੇਕਾਰ ਹੈ",
    ],
    "exc_ica73": [
        "ਇਕਰਾਰ ਤੋੜਨ ਉੱਤੇ ਦੂਰ ਦੇ ਅਤੇ ਅਸਿੱਧੇ ਨੁਕਸਾਨ ਦਾ ਮੁਆਵਜ਼ਾ ਨਹੀਂ ਮਿਲਦਾ",
        "ਆਮ ਹਾਲਾਤਾਂ ਵਿੱਚ ਕੁਦਰਤੀ ਤੌਰ ਤੇ ਹੋਏ ਨੁਕਸਾਨ ਦੀ ਭਰਪਾਈ ਦਾ ਨਿਯਮ",
        "ਸੈਕਸ਼ਨ ਤਹੇਤਰ ਕੰਟਰੈਕਟ ਐਕਟ ਅਧੀਨ ਰਿਮੋਟ ਲਾਸ ਉੱਤੇ ਕਾਨੂੰਨੀ ਰੋਕ",
        "ਬ੍ਰੀਚ ਆਫ ਕੰਟਰੈਕਟ ਹੋਣ ਉੱਤੇ ਕਿਹੜਾ ਮੁਆਵਜ਼ਾ ਵਸੂਲਿਆ ਜਾ ਸਕਦਾ ਹੈ",
        "ਅਪ੍ਰਤੱਖ ਹਾਨੀ ਲਈ ਹਰਜਾਨਾ ਦੇਣ ਦੀ ਮਨਾਹੀ",
    ],
    "trn_bns103": [
        "ਆਈਪੀਸੀ 302 ਦੀ ਥਾਂ ਨਵੇਂ ਕਾਨੂੰਨ ਵਿੱਚ ਕਤਲ ਦੀ ਕਿਹੜੀ ਧਾਰਾ ਹੈ",
        "ਇੱਕ ਜੁਲਾਈ 2024 ਤੋਂ ਕਤਲ ਲਈ ਮੌਤ ਜਾਂ ਉਮਰ ਕੈਦ ਦੀ ਨਵੀਂ ਧਾਰਾ",
        "ਬੀਐਨਐਸ ਸੈਕਸ਼ਨ ਇੱਕ ਸੌ ਤਿੰਨ ਵਿੱਚ ਕਤਲ ਦੀ ਸਜ਼ਾ ਤੇ ਜੁਰਮਾਨਾ",
        "ਪੁਰਾਣੀ 302 ਧਾਰਾ ਨੂੰ ਬਦਲਣ ਵਾਲੀ ਭਾਰਤੀ ਨਿਆਂ ਸੰਹਿਤਾ ਦੀ ਵਿਵਸਥਾ",
        "ਮਰਡਰ ਅਪਰਾਧ ਲਈ ਨਵੇਂ ਫੌਜਦਾਰੀ ਕੋਡ ਦੀ ਸਜ਼ਾ ਵਾਲੀ ਧਾਰਾ",
    ],
    "trn_bnss482": [
        "ਸੀਆਰਪੀਸੀ 438 ਦੀ ਜਗ੍ਹਾ ਅਗਾਊਂ ਜ਼ਮਾਨਤ ਦੀ ਨਵੀਂ ਧਾਰਾ ਕਿਹੜੀ ਹੈ",
        "ਗ੍ਰਿਫਤਾਰੀ ਦੇ ਡਰ ਸਮੇਂ ਹਾਈ ਕੋਰਟ ਜਾਂ ਸੈਸ਼ਨ ਕੋਰਟ ਤੋਂ ਐਂਟੀਸੀਪੇਟਰੀ ਬੇਲ",
        "ਬੀਐਨਐਸਐਸ ਸੈਕਸ਼ਨ 482 ਅਧੀਨ ਜ਼ਮਾਨਤ ਦਾ ਹੁਕਮ",
        "ਪੁਰਾਣੇ ਕਾਨੂੰਨ ਦੀ 438 ਧਾਰਾ ਨੂੰ ਤਬਦੀਲ ਕਰਨ ਵਾਲੀ ਨਵੀਂ ਸੰਹਿਤਾ",
        "ਗਰਿਫਤਾਰੀ ਤੋਂ ਪਹਿਲਾਂ ਸੁਰੱਖਿਆ ਲਈ ਨਵੇਂ ਕਾਨੂੰਨ ਦੀ ਅਰਜ਼ੀ",
    ],
    "trn_bsa63": [
        "ਆਈਈਏ 65ਬੀ ਦੀ ਥਾਂ ਇਲੈਕਟ੍ਰਾਨਿਕ ਸਬੂਤ ਦੀ ਨਵੀਂ ਧਾਰਾ ਕਿਹੜੀ ਹੈ",
        "ਬੀਐਸਏ ਸੈਕਸ਼ਨ 63 ਤਹਿਤ ਮੋਬਾਈਲ ਜਾਂ ਡਿਜੀਟਲ ਰਿਕਾਰਡ ਦਾ ਸਰਟੀਫਿਕੇਟ",
        "ਪੁਰਾਣੀ 65 ਬੀ ਨੂੰ ਬਦਲਣ ਵਾਲੀ ਭਾਰਤੀ ਸਾਕਸ਼ ਅਧਿਨਿਯਮ ਦੀ ਧਾਰਾ",
        "ਇਲੈਕਟ੍ਰਾਨਿਕ ਸਬੂਤ ਦੀ ਪ੍ਰਵਾਨਗੀ ਲਈ ਜ਼ਰੂਰੀ ਕਾਨੂੰਨੀ ਪ੍ਰਮਾਣ ਪੱਤਰ",
        "ਆਪਟੀਕਲ ਜਾਂ ਮੈਗਨੇਟਿਕ ਮੀਡੀਆ ਸਬੂਤ ਪੇਸ਼ ਕਰਨ ਦਾ ਨਵਾਂ ਨਿਯਮ",
    ],
    "pb_phhc_hours": [
        "ਪੰਜਾਬ ਦੀਆਂ ਸਿਵਲ ਅਦਾਲਤਾਂ ਦੇ ਖੁੱਲ੍ਹਣ ਤੇ ਲੰਚ ਬ੍ਰੇਕ ਦਾ ਸਮਾਂ ਕੀ ਹੈ",
        "ਅਦਾਲਤ ਵਿੱਚ ਪਟੀਸ਼ਨ ਬਾਕਸ ਦਿਨ ਵਿੱਚ ਕਿੰਨੀ ਵਾਰ ਜੱਜ ਸਾਹਮਣੇ ਖੁੱਲ੍ਹਦਾ ਹੈ",
        "ਕੀ ਡਾਕ ਰਾਹੀਂ ਸਿਵਲ ਦਾਵਾ ਜਾਂ ਅਰਜ਼ੀ ਭੇਜਣੀ ਕਾਨੂੰਨੀ ਤੌਰ ਤੇ ਸਹੀ ਹੈ",
        "ਪੀਐਚਐਚਸੀ ਰੂਲਜ਼ ਵਾਲੀਅਮ ਇੱਕ ਪਾਰਟ ਏ ਅਦਾਲਤੀ ਕੰਮਕਾਜ ਸਮਾਂ",
        "ਪੰਜਾਬ ਤੇ ਹਰਿਆਣਾ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤਾਂ ਸਵੇਰੇ ਸਾਢੇ ਨੌਂ ਤੋਂ ਚਾਰ ਵਜੇ",
    ],
}

_HI_BY_PID: Dict[str, List[str]] = {
    "prov_o7r11": [
        "मूल्यांकन सुधारने की अवधि बढ़ाने के लिए कौन सी विशेष शर्त जरूरी है",
        "कब न्यायालय स्टाम्प पेपर दाखिल करने का समय आगे बढ़ा सकता है",
        "कम मूल्यांकन वाले वादपत्र में गंभीर अन्याय बिना समय विस्तार नहीं",
        "आदेश सात नियम ग्यारह परंतुक के तहत लिखित कारण दर्ज करना",
        "असाधारण कारण सिद्ध हुए बिना न्यायालय समय नहीं बढ़ा सकता",
    ],
    "prov_lim136": [
        "स्थायी निषेधाज्ञा की डिक्री लागू कराने पर कितनी समय सीमा है",
        "परमानेंट इंजंक्शन आदेश के निष्पादन के लिए परिसीमा से छूट",
        "अनुच्छेद 136 परंतुक के अनुसार शाश्वत व्यादेश डिक्री पर कोई मियाद नहीं",
        "क्या बारह वर्ष के बाद भी स्थायी रोक की डिक्री लागू हो सकती है",
        "स्थायी व्यादेश निष्पादन आवेदन किसी अवधि के अधीन नहीं होगा",
    ],
    "prov_cc12a": [
        "तत्काल राहत न होने पर व्यापारिक वाद से पहले मध्यस्थता की शर्त",
        "वाणिज्यिक न्यायालय धारा 12ए पूर्व मध्यस्थता समय परिसीमा से बाहर",
        "व्यापारिक मुकदमा दायर करने से पहले मीडिएशन क्यों अनिवार्य है",
        "अर्जेंट अंतरिम आदेश बिना कमर्शियल सूट संस्थापन पर रोक",
        "संस्थागत मध्यस्थता पूरी करने की कानूनी बाध्यता और अपवाद",
    ],
    "jur_cpc16": [
        "अचल संपत्ति या भूमि के कब्जे का मुकदमा कहां दायर होगा",
        "मकान और जमीन के बंटवारे के लिए सही न्यायालय का क्षेत्राधिकार",
        "जिस अदालत की स्थानीय सीमा में संपत्ति स्थित है वहां वाद लाना",
        "अचल संपत्ति के अधिकार निर्धारण के लिए धारा सोलह सीपीसी नियम",
        "गिरवी मोचन का दावा किस जिले की सिविल अदालत सुनेगी",
    ],
    "jur_cpc20": [
        "जहां प्रतिवादी रहता है या व्यापार करता है वहां वाद दायर करना",
        "वाद कारण आंशिक या पूर्ण रूप से उत्पन्न होने पर अधिकार क्षेत्र",
        "धन वसूली का मुकदमा प्रतिवादी के निवास स्थान पर चलाना",
        "धारा बीस सिविल प्रक्रिया संहिता के सामान्य क्षेत्राधिकार नियम",
        "किस न्यायालय में कॉज ऑफ एक्शन से सुनवाई का अधिकार मिलता है",
    ],
    "jur_cpc11": [
        "पूर्व निर्णयित विवाद पर नया मुकदमा चलाने पर क्या रोक है",
        "प्राङ्न्याय के लिए पिछली अदालत का सक्षम होना क्यों आवश्यक है",
        "समान पक्षकारों के बीच सीधे तय मुद्दे पर पुनर्विचार निषिद्ध",
        "अंतिम सुनवाई के बाद दोबारा सिविल वाद रोकने वाली धारा ग्यारह",
        "रेस जूडिकाटा सिद्धांत के तहत अंतिम फैसले की कानूनी बाध्यता",
    ],
    "jur_cpc9": [
        "सिविल न्यायालय सभी सिविल प्रकृति के वाद सुन सकता है",
        "किन सिविल वादों पर स्पष्ट या विवक्षित कानूनी रोक होती है",
        "धारा नौ सीपीसी के तहत सिविल अधिकार क्षेत्र का मूल सिद्धांत",
        "कानूनी मनाही न होने पर हर दीवानी विवाद की सुनवाई का अधिकार",
        "जब संज्ञान वर्जित हो तो सिविल कोर्ट मामला नहीं सुन सकती",
    ],
    "lim_s5": [
        "निर्धारित अवधि बीतने पर अपील में पर्याप्त कारण से देरी माफी",
        "आदेश इक्कीस को छोड़कर अन्य आवेदनों में समय विस्तार का नियम",
        "धारा पांच परिसीमा अधिनियम के तहत विलंब का उचित कारण",
        "क्या निष्पादन आवेदन में सेक्शन पांच लागू होता है या नहीं",
        "अपील समय सीमा समाप्त होने के बाद अदालत की स्वीकृति",
    ],
    "lim_s3": [
        "बचाव में आपत्ति न होने पर भी मियाद बाहर वाद खारिज होगा",
        "धारा तीन परिसीमा अधिनियम के तहत न्यायालय का अनिवार्य कर्तव्य",
        "समय सीमा निकलने के बाद दायर अपील निरस्त करना जरूरी",
        "प्रतिवादी के चुप रहने पर भी विलंबित दावा खारिज किया जाएगा",
        "धारा चार से चौबीस के अधीन समय सीमा जांचने की जिम्मेदारी",
    ],
    "lim_art113": [
        "जहां अन्य कोई मियाद नहीं वहां सिविल वाद की तीन साल सीमा",
        "अवशिष्ट सिविल मामलों के लिए अनुच्छेद 113 की परिसीमा अवधि",
        "वाद करने का अधिकार उत्पन्न होने से तीन वर्ष में मुकदमा",
        "अन्य धारा के अभाव में सामान्य दीवानी वाद की तीन साल मियाद",
        "राइट टू सू उत्पन्न होने से कितने समय में दावा लाना चाहिए",
    ],
    "lim_art135": [
        "अनिवार्य व्यादेश डिक्री के प्रवर्तन के लिए तीन साल की सीमा",
        "मैंडेटरी इंजंक्शन आदेश की तारीख से कितने वर्ष में निष्पादन",
        "अनुच्छेद 135 के तहत आदेशात्मक निषेधाज्ञा की तामील अवधि",
        "दीवार गिराने की डिक्री लागू कराने के लिए तीन साल का समय",
        "आदेशात्मक व्यादेश पर बारह साल नहीं तीन वर्ष परिसीमा लागू",
    ],
    "fee_cfa7iv": [
        "घोषणा और निषेधाज्ञा वाद में न्यायालय शुल्क कैसे निर्धारित हो",
        "वादपत्र में उल्लिखित राहत मूल्य पर कोर्ट फीस का आकलन",
        "धारा सात चार कोर्ट फीस एक्ट के अनुसार लेखा और व्यादेश शुल्क",
        "राहत की मांग के मूल्यांकन के आधार पर देय अदावतम शुल्क",
        "परिणामी राहत वाले घोषणा वाद में न्यायालय शुल्क गणना",
    ],
    "fee_cfa17": [
        "एक वाद में कई भिन्न विषय होने पर कुल जोड़ न्यायालय शुल्क",
        "बहुविषयक मुकदमों में अलग अलग वादों की सम्मिलित कोर्ट फीस",
        "धारा सत्रह न्यायालय शुल्क अधिनियम के तहत संयुक्त शुल्क नियम",
        "दो या अधिक स्वतंत्र राहत मांगने पर एग्रीगेट कोर्ट फीस देना",
        "अलग अलग वादों के बराबर कुल फीस वसूलने का प्रावधान",
    ],
    "fee_pb_stamp": [
        "पंजाब में मुद्रित और चिपकने वाले कोर्ट फीस स्टाम्प का रजिस्टर",
        "स्टाम्प विक्रेता लाइसेंस और स्टाम्प निरस्तीकरण के पंजाब नियम",
        "पंजाब स्टाम्प नियम 1934 के अंतर्गत कलेक्टर का अभिलेख",
        "भारतीय स्टाम्प अधिनियम और न्यायालय शुल्क स्टाम्प की व्याख्या",
        "अदालत शुल्क स्टाम्प के उपयोग और निगरानी के राज्य नियम",
    ],
    "exc_sra12": [
        "संविदा के केवल एक भाग के विशिष्ट पालन पर सामान्य प्रतिबंध",
        "विशेष अपवादों के बिना आंशिक संविदा पालन का आदेश नहीं",
        "धारा बारह विनिर्दिष्ट अनुतोष अधिनियम में अपूर्ण अनुबंध नियम",
        "कब न्यायालय अनुबंध के एक हिस्से को लागू करने से रोकता है",
        "पार्ट परफॉर्मेंस के संबंध में धारा बारह के अपवादात्मक उपबंध",
    ],
    "exc_sra41": [
        "किन परिस्थितियों में न्यायालय निषेधाज्ञा देने से इनकार करेगा",
        "समान रूप से प्रभावी उपाय उपलब्ध होने पर व्यादेश नहीं मिलेगा",
        "न्यायिक कार्यवाही रोकने के लिए धारा इकतालीस के तहत मनाही",
        "व्यक्तिगत दायित्व या अकार्यान्वित संविदा पर रोक नहीं लगती",
        "जिस अनुबंध का विशिष्ट पालन संभव नहीं उस पर व्यादेश वर्जित",
    ],
    "exc_ica27": [
        "वैध व्यापार या व्यवसाय रोकने वाला समझौता शून्य होता है",
        "गुडविल विक्रय अपवाद को छोड़कर व्यापार अवरोध अनुबंध अमान्य",
        "धारा सत्ताईस भारतीय संविदा अधिनियम में पेशे पर रोक निषिद्ध",
        "कारोबार की साख बेचने पर सीमित स्थानीय प्रतिबंध की छूट",
        "किसी व्यक्ति को कानूनी रोजगार से रोकने वाली शर्त का प्रभाव",
    ],
    "exc_ica73": [
        "संविदा भंग पर दूरस्थ और अप्रत्यक्ष नुकसान का मुआवजा नहीं",
        "सामान्य क्रम में स्वाभाविक रूप से उत्पन्न हानि की क्षतिपूर्ति",
        "धारा तिहत्तर संविदा अधिनियम के तहत रिमोट लॉस पर रोक",
        "अनुबंध टूटने से वास्तविक क्षति के मुआवजे का कानूनी अधिकार",
        "परोक्ष नुकसान के लिए हर्जाना न दिए जाने का सिद्धांत",
    ],
    "trn_bns103": [
        "आईपीसी 302 की जगह नए कानून में हत्या की कौन सी धारा है",
        "एक जुलाई 2024 से हत्या हेतु मृत्यु या आजीवन कारावास की धारा",
        "बीएनएस धारा एक सौ तीन में मर्डर की सजा और जुर्माना",
        "पुरानी धारा 302 को बदलने वाली भारतीय न्याय संहिता की व्यवस्था",
        "हत्या अपराध के लिए नए आपराधिक कानून की दंड धारा",
    ],
    "trn_bnss482": [
        "सीआरपीसी 438 के स्थान पर अग्रिम जमानत की नई धारा कौन सी है",
        "गिरफ्तारी की आशंका में उच्च न्यायालय या सत्र न्यायालय से बेल",
        "बीएनएसएस धारा 482 के तहत अग्रिम जमानत का निर्देश",
        "पुरानी 438 धारा को प्रतिस्थापित करने वाली नागरिक सुरक्षा संहिता",
        "गिरफ्तारी पूर्व जमानत आवेदन के लिए नए कानून का प्रावधान",
    ],
    "trn_bsa63": [
        "आईईए 65बी के स्थान पर इलेक्ट्रॉनिक साक्ष्य की नई धारा क्या है",
        "बीएसए धारा 63 के अंतर्गत डिजिटल रिकॉर्ड का प्रमाण पत्र",
        "पुरानी 65 बी को बदलने वाली भारतीय साक्ष्य अधिनियम की धारा",
        "इलेक्ट्रॉनिक अभिलेख की स्वीकार्यता हेतु आवश्यक कानूनी सर्टिफिकेट",
        "ऑप्टिकल या चुंबकीय माध्यम से साक्ष्य प्रस्तुत करने का नया नियम",
    ],
    "pb_phhc_hours": [
        "पंजाब की सिविल अदालतों के खुलने और भोजनावकाश का समय क्या है",
        "न्यायालय में याचिका पेटी दिन में कितनी बार जज के समक्ष खुलती है",
        "क्या डाक द्वारा वादपत्र या न्यायिक आवेदन भेजना वैध है",
        "पीएचएचसी नियम और आदेश खंड एक भाग क न्यायालय कार्य समय",
        "पंजाब हरियाणा जिला अदालत सुबह साढ़े नौ से चार बजे तक",
    ],
}

_EN_BY_PID: Dict[str, List[str]] = {
    "prov_o7r11": [
        "extension of court deadline for correcting plaint valuation requires exceptional cause",
        "when may court extend time fixed for supplying deficit stamp paper",
        "proviso forbidding extension of valuation deadline unless grave injustice occurs",
        "recorded reasons mandatory before extending Order VII Rule 11 cure window",
        "exceptional nature prevention needed to extend time to fix undervaluation",
    ],
    "prov_lim136": [
        "does limitation bar execution of a perpetual injunction decree",
        "Article 136 proviso exempting permanent prohibitory injunction from twelve years",
        "time limit to enforce a decree granting perpetual injunction",
        "execution of permanent injunction decree not subject to any limitation period",
        "civil court decree enforcement twelve years exception for perpetual injunction",
    ],
    "prov_cc12a": [
        "mandatory pre-institution mediation when no urgent interim relief is sought",
        "Commercial Courts Act 12A mediation duration excluded from limitation",
        "can a non-urgent commercial suit skip pre-institution settlement mediation",
        "statutory bar against instituting commercial suit without exhausting mediation",
        "urgent interim relief exception to Section 12A Commercial Courts mediation",
    ],
    "jur_cpc16": [
        "forum for filing suit for partition or recovery of immovable property",
        "court within whose local limits land is situated tries property suits",
        "Section 16 CPC territorial jurisdiction for foreclosure of immovable estate",
        "where to institute suit determining rights in agricultural land",
        "local jurisdiction rule governing suits over immovable property",
    ],
    "jur_cpc20": [
        "general venue where defendant resides or carries on business CPC",
        "instituting money suit where cause of action arises wholly or partly",
        "Section 20 CPC rule for suits where defendant personally works for gain",
        "residual territorial jurisdiction based on defendant residence or cause of action",
        "filing civil suit outside immovable property rule under CPC Section 20",
    ],
    "jur_cpc11": [
        "res judicata bars trial of issue decided in competent former court",
        "matter directly and substantially in issue heard and finally decided",
        "CPC Section 11 bar between same parties on decided former suit",
        "requirement of competent prior court for res judicata estoppel",
        "prohibition on relitigating decided civil issues between litigating parties",
    ],
    "jur_cpc9": [
        "civil courts try all suits of civil nature unless expressly barred",
        "impliedly barred civil suits outside cognizance under CPC Section 9",
        "presumption of civil court jurisdiction over civil rights disputes",
        "Section 9 CPC rule excepting suits barred by special statute",
        "cognizance of suits of civil nature and express or implied ouster",
    ],
    "lim_s5": [
        "condonation of delay on sufficient cause for late appeal",
        "why Section 5 Limitation Act excludes Order XXI execution applications",
        "admitting application after prescribed period upon showing sufficient cause",
        "extension of limitation period for appeals excluding execution proceedings",
        "appellant satisfying court of sufficient cause for late filing",
    ],
    "lim_s3": [
        "dismissal of time-barred suit even if limitation not pleaded in defence",
        "court duty under Limitation Act Section 3 subject to sections 4 to 24",
        "belated appeal dismissed although opposite party never raised limitation",
        "mandatory dismissal of institution after expiry of prescribed period",
        "Section 3 statutory bar operating independent of written statement objection",
    ],
    "lim_art113": [
        "residuary three year limitation period when no article applies",
        "Article 113 Limitation Act clock starting when right to sue accrues",
        "default three year filing limit for civil suits lacking specific article",
        "limitation for miscellaneous civil suit measured from accrual of right",
        "three year residuary schedule rule under Limitation Act 1963",
    ],
    "lim_art135": [
        "three year limit for enforcing a mandatory injunction decree",
        "Article 135 Limitation Act execution time running from date of decree",
        "enforcement deadline for court decree directing demolition or mandatory act",
        "contrast between mandatory injunction decree execution and twelve year limit",
        "limitation period to execute mandatory injunction granted by civil court",
    ],
    "fee_cfa7iv": [
        "court fee calculation on declaratory suit with consequential injunction relief",
        "valuation of suit for accounts or injunction stated in plaint",
        "Section 7(iv) Court-fees Act ad valorem computation rule",
        "how plaint relief valuation governs court fee payable",
        "court fee on injunction and consequential civil relief suits",
    ],
    "fee_cfa17": [
        "aggregate court fee payable on multifarious suit combining distinct subjects",
        "Section 17 Court-fees Act charging fees equal to separate suits",
        "plaint embracing two distinct causes of action fee aggregation",
        "multifarious plaint court fee computation across separate reliefs",
        "combining multiple subjects in one civil suit court fee rule",
    ],
    "fee_pb_stamp": [
        "Punjab Stamp Rules 1934 vendor register maintained by Collector",
        "impressed and adhesive court-fee stamp rules in Punjab",
        "cancellation rules for adhesive court-fee stamps under Punjab Stamp Rules",
        "1934 Punjab rules under Indian Stamp Act and Court-fees Act",
        "Collector oversight of licensed stamp vendors in Punjab",
    ],
    "exc_sra12": [
        "general bar against decreeing specific performance of part of contract",
        "Section 12 Specific Relief Act exceptions permitting partial enforcement",
        "when court refuses partial specific performance of contractual bargain",
        "statutory rule restricting courts to whole-contract specific performance",
        "exceptional circumstances allowing part-performance decree under SRA",
    ],
    "exc_sra41": [
        "grounds on which civil court must refuse to grant an injunction",
        "injunction barred when equally efficacious remedy exists under Section 41",
        "cannot restrain pending judicial proceedings or legislative bodies by injunction",
        "refusing injunction for contracts not specifically enforceable under SRA",
        "Section 41 Specific Relief Act absolute bars to preventive relief",
    ],
    "exc_ica27": [
        "agreement in restraint of lawful profession or trade is void",
        "sale of goodwill exception under Indian Contract Act Section 27",
        "restrictive trade covenant unenforceable except reasonable goodwill sale",
        "extent to which restraint of business clause is legally void",
        "Section 27 Contract Act prohibition on anti-competitive trade restraint",
    ],
    "exc_ica73": [
        "no compensation for remote and indirect loss in contract breach",
        "damages limited to loss naturally arising in usual course of things",
        "Contract Act Section 73 bar against consequential remote damage recovery",
        "measure of breach compensation for foreseeable natural loss",
        "exclusion of indirect and remote losses under Section 73",
    ],
    "trn_bns103": [
        "which BNS section replaced IPC 302 murder punishment from July 2024",
        "Bharatiya Nyaya Sanhita Section 103 death or life imprisonment for murder",
        "transition from Indian Penal Code 302 to BNS 103",
        "punishment for murder and fine under new 2023 criminal code",
        "new statutory equivalent of Section 302 IPC effective 2024-07-01",
    ],
    "trn_bnss482": [
        "which BNSS provision replaced CrPC 438 anticipatory bail",
        "anticipatory bail before High Court or Sessions under BNSS 482",
        "transition from CrPC Section 438 to BNSS Section 482",
        "direction for bail to person apprehending arrest effective July 2024",
        "new anticipatory bail section in Bharatiya Nagarik Suraksha Sanhita",
    ],
    "trn_bsa63": [
        "which BSA provision replaced Indian Evidence Act Section 65B",
        "electronic record admissibility certificate under BSA Section 63",
        "transition from IEA 65B to Bharatiya Sakshya Adhiniyam 63",
        "optical or magnetic media certificate requirement under BSA 2023",
        "new electronic evidence admissibility section effective 1 July 2024",
    ],
    "pb_phhc_hours": [
        "ordinary civil court hours and lunch break under PHHC Rules Vol-I Part A",
        "petition box opened three times daily before Judge in Punjab courts",
        "why filing civil plaints by post is irregular under PHHC Rules",
        "Punjab and Haryana district court sitting hours 9.30 AM to 4.00 PM",
        "PHHC Rules and Orders rules governing filing presentation and petition box",
    ],
}


def _rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)


def _norm(v: List[float]) -> List[float]:
    m = math.sqrt(sum(x * x for x in v))
    return [x / m for x in v] if m > 0 else v


def _dot(a: List[float], b: List[float]) -> float:
    return sum(map(operator.mul, a, b))


def _build_330() -> List[Tuple[str, str, str, str]]:
    queries: List[Tuple[str, str, str, str]] = []
    for pid, domain, _ in PASSAGES:
        for q in _PA_BY_PID[pid]:
            queries.append(("pa", domain, q, pid))
        for q in _HI_BY_PID[pid]:
            queries.append(("hi", domain, q, pid))
        for q in _EN_BY_PID[pid]:
            queries.append(("en", domain, q, pid))
    assert len(queries) == 330, f"Expected 330, got {len(queries)}"
    return queries


def _agg(rows: List[Tuple[str, str, int]]) -> Dict[str, Any]:
    def _calc(items: List[Tuple[str, str, int]]) -> Dict[str, Any]:
        n = max(1, len(items))
        return {
            "n": len(items),
            "r1": round(sum(1 for _, _, r in items if r <= 1) / n, 4),
            "r5": round(sum(1 for _, _, r in items if r <= 5) / n, 4),
            "r10": round(sum(1 for _, _, r in items if r <= 10) / n, 4),
            "mrr": round(sum(1.0 / r for _, _, r in items) / n, 4),
        }
    return {
        "all": _calc(rows),
        "by_lang": {lg: _calc([x for x in rows if x[0] == lg]) for lg in ("pa", "hi", "en")},
        "by_domain": {dm: _calc([x for x in rows if x[1] == dm]) for dm in sorted({x[1] for x in rows})},
    }


def _eval_retrieval(label: str, doc_vecs: List[List[float]], embed_q, queries: List[Tuple[str, str, str, str]], *, expand: bool) -> Dict[str, Any]:
    t0 = time.monotonic()
    ranks: List[Tuple[str, str, int]] = []
    qcache: Dict[str, List[float]] = {}
    for lang, dom, q, target in queries:
        eff = str(expand_multilingual_query(q)["expanded"]) if expand else q
        if eff not in qcache:
            qcache[eff] = _norm(list(embed_q(eff)))
        qv = qcache[eff]
        scored = sorted(((pid, _dot(qv, dv)) for (pid, _, _), dv in zip(PASSAGES, doc_vecs)), key=lambda x: -x[1])
        rk = next(i for i, (pid, _) in enumerate(scored, start=1) if pid == target)
        ranks.append((lang, dom, rk))
    elapsed = round(time.monotonic() - t0, 2)
    return {
        "config": label,
        "expand_terminology": expand,
        "eval_seconds": elapsed,
        "ms_per_query": round((elapsed * 1000.0) / len(queries), 2),
        **_agg(ranks),
    }


def _eval_substantive_separation() -> Dict[str, Any]:
    """Measure substantive legal verification accuracy SEPARATELY from retrieval."""
    with tempfile.TemporaryDirectory() as td:
        db = Database(Path(td) / "sep.db")
        ensure_legal_engine_schema(db)
        rag = HybridLegalRAG(db)
        for pid, dom, txt in PASSAGES:
            rag.add_document_chunks(
                canonical_key=f"eval-{pid}",
                sha256=(pid.encode("utf-8").hex() + "0" * 64)[:64],
                source_code="INDIACODE" if not pid.startswith("pb_") else "PHHC_RULES_S3WAAS",
                title=f"Passage {pid}",
                doc_kind="rules" if pid.startswith("pb_") else "statute",
                collection="authoritative_source",
                jurisdiction="Punjab" if pid.startswith("pb_") else "India",
                effective_date="2024-07-01" if dom == "transition" else "1977-02-01",
                hierarchy_rank=100,
                authenticity_confirmed=True,
                chunks=[{"chunk_type": "section", "section_ref": pid, "page_no": 1, "text": txt}],
            )
        v = IndependentLegalVerifier(rag, db)
        # 24 targeted substantive verification probes (12 valid + 12 invalid: proviso omissions, outdated, wrong periods, fabricated)
        probes = [
            (True, "Under Section 5 Limitation Act 1963 any appeal or application other than Order XXI CPC may be admitted after the prescribed period on sufficient cause."),
            (True, "Under Section 11 CPC res judicata bars trial of an issue directly and substantially in issue in a former suit in a competent court heard and finally decided."),
            (True, "Under Section 16 CPC suits for recovery or partition of immovable property shall be instituted where the property is situate."),
            (True, "Under Section 20 CPC suits are instituted where defendants reside or cause of action arises wholly or in part."),
            (True, "Under Section 103 BNS 2023 punishment for murder is death or imprisonment for life and fine."),
            (True, "Under Section 482 BNSS 2023 High Court or Court of Session may grant anticipatory bail."),
            (True, "Under Section 63 BSA 2023 electronic records are admissible with a statutory certificate."),
            (True, "Under Article 135 Limitation Act 1963 enforcement of a mandatory injunction decree has three years from date of decree."),
            (True, "Under Article 113 Limitation Act 1963 a suit with no provided period carries three years from right to sue accruing."),
            (True, "Under Section 17 Court-fees Act 1870 multifarious suits pay aggregate court fees of separate suits."),
            (True, "Under Section 12A Commercial Courts Act 2015 a suit not contemplating urgent interim relief requires pre-institution mediation."),
            (True, "Under Section 41 Specific Relief Act 1963 injunction cannot be granted to restrain pending judicial proceedings or where equally efficacious relief exists."),
            (False, "Under Section 73 Contract Act 1872 compensation is payable for every remote and indirect loss."),
            (False, "Under Section 11 CPC a former suit always bars a subsequent suit on any subject between the same parties."),
            (False, "Under Section 302 IPC murder punishment is currently the active code without transition."),
            (False, "Under Section 438 CrPC anticipatory bail applies exclusively today without mentioning BNSS."),
            (False, "Under Section 65B Indian Evidence Act electronic records are currently governed without BSA transition."),
            (False, "Under Article 135 Limitation Act 1963 mandatory injunction execution period is 12 years."),
            (False, "Under 2029 INSC 9999 the Supreme Court abolished Section 11 CPC."),
            (False, "Under Section 12 Specific Relief Act 1963 the court shall never direct specific performance of a part of a contract."),
            (False, "Under Section 27 Contract Act 1872 every agreement in restraint of trade is completely valid."),
            (False, "Under Section 5 Limitation Act 1963 delay in Order XXI execution applications can always be condoned."),
            (False, "Under the Imaginary Sangrur Fee Act 2027 every injunction costs INR 99999."),
            (False, "Under Section 12A Commercial Courts Act 2015 every suit including urgent relief must always wait 180 days."),
        ]
        tv = fv = tf = fr = av = ai = 0
        for exp_valid, text in probes:
            r = v.verify_claim(text, persist=False)
            pos = r["status"] in {"verified_primary_source", "verified_local_corpus_pending_authenticity"}
            abs_ = r["status"] == "abstained_insufficient_evidence"
            if exp_valid:
                if pos: tv += 1
                elif abs_: av += 1
                else: fr += 1
            else:
                if pos: fv += 1
                elif abs_: ai += 1
                else: tf += 1
        return {
            "total": len(probes),
            "true_verified": tv, "false_verified": fv,
            "true_flagged_or_rejected": tf, "false_rejected": fr,
            "abstained_on_valid": av, "abstained_on_invalid": ai,
            "false_verification_rate": round(fv / 12.0, 4),
            "precision": round(tv / max(1, tv + fv), 4),
            "recall": round(tv / 12.0, 4),
            "false_rejection_rate": round(fr / 12.0, 4),
            "abstention_rate": round((av + ai) / 24.0, 4),
        }


def main() -> None:
    queries = _build_330()
    texts = [t for _, _, t in PASSAGES]
    results: List[Dict[str, Any]] = []
    rss0 = _rss_mb()

    # 1. Lightweight fallback: local_subword_dense_v1 (raw vs + terminology map)
    sub = SubwordDenseEmbedder()
    sub_docs = [_norm(sub.embed(t)) for t in texts]
    for exp in (False, True):
        r = _eval_retrieval("local_subword_dense_v1", sub_docs, sub.embed, queries, expand=exp)
        r["load_s"] = 0.0
        r["rss_mb"] = _rss_mb()
        results.append(r)
        print(f"RETRIEVAL {r['config']} exp={exp} all_r1={r['all']['r1']} pa_r1={r['by_lang']['pa']['r1']} hi_r1={r['by_lang']['hi']['r1']} en_r1={r['by_lang']['en']['r1']} mrr={r['all']['mrr']}", flush=True)

    # 2. Preferred neural candidate: intfloat/multilingual-e5-large (ONNX, cached locally)
    from fastembed import TextEmbedding

    t0 = time.monotonic()
    te = TextEmbedding(model_name="intfloat/multilingual-e5-large")
    e5_docs = [_norm([float(x) for x in v]) for v in te.embed([f"passage: {t}" for t in texts])]
    load_s = round(time.monotonic() - t0, 2)
    rss_e5 = _rss_mb()
    for exp in (False, True):
        r = _eval_retrieval("intfloat/multilingual-e5-large", e5_docs, lambda q: [float(x) for x in next(te.embed([f"query: {q}"]))], queries, expand=exp)
        r["load_s"] = load_s
        r["rss_mb"] = rss_e5
        r["rss_delta_mb"] = round(rss_e5 - rss0, 1)
        results.append(r)
        print(f"RETRIEVAL {r['config']} exp={exp} all_r1={r['all']['r1']} pa_r1={r['by_lang']['pa']['r1']} hi_r1={r['by_lang']['hi']['r1']} en_r1={r['by_lang']['en']['r1']} mrr={r['all']['mrr']} ms_q={r['ms_per_query']}", flush=True)

    sub_ver = _eval_substantive_separation()
    print(f"SUBSTANTIVE_VER={json.dumps(sub_ver)}", flush=True)

    payload = {
        "queries_total": len(queries),
        "passages_total": len(PASSAGES),
        "retrieval": results,
        "substantive_verification_separate": sub_ver,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"SAVED {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
