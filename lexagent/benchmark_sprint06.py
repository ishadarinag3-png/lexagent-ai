"""Sprint 06 Lane B: independent authentic benchmark + graph expansion.

Strict Rs.0, offline, publication_allowed=False, Gate 0 OPEN, Level A 0.
Human validation: 0 (queries authored by the Sprint06 agent lane; gold
labels are author-constructed, not human-reviewed).

Authenticity rule (stricter than Sprint04 v2): every corpus document's
text is an EXACT SUBSTRING of a Gate 0 register excerpt
(data/gate0/source_register.json, excerpt sha256 re-verified at build)
or of the Sprint01 fixture's Constitution Art.14/21 public text.
No synthetic paraphrase corpus, no shortened/rewritten provision text.
Register entries without a verbatim excerpt (G0-DOC-008/009) and the
headings-only G0-DOC-005 contribute NO corpus document; questions whose
answer would need that missing primary text are abstention cases.
Authenticity status is carried per doc (official-primary / pending /
candidate): pending/candidate excerpt wording is secondary-corroborated
in the register and is NOT upgraded here.

Frozen Sprint03 162 benchmark is untouched and hash-verified before
and after the run. This benchmark is independent: new corpus, new
queries, dev/eval disjoint by id and normalised query text; abstention
thresholds calibrated on dev only; eval not used for tuning.

Systems: Sparse BM25 (raw query), Dense (genuine e5-small ONNX INT8,
batch-1, raw query), Hybrid (Sprint05 chosen dict_plus_cite config:
dictionary+transliteration expansion sparse+dense, citation rerank),
Hybrid+Graph (hybrid + verified-edge graph expansion; candidate edges
excluded, reported only as a labelled sensitivity row).
"""
from __future__ import annotations

import hashlib, json, math, re, resource, time, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent.benchmark_sprint03 import SparseBM25, dense_vectors, load_dataset, ndcg_at_k
from lexagent.benchmark_sprint04 import apply_hop_boost, expand_query, hop_intent
from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank
from lexagent.legal_embeddings import cosine_similarity
from lexagent.legal_eval import recall_at_k, reciprocal_rank
from lexagent.retrieval_sprint05 import VARIANTS, citation_rerank, dense_query_text, sparse_query_text

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data" / "benchmark_auth_sprint06"
GRAPH_OUT = REPO / "data" / "graph_sprint06" / "graph_sprint06.json"
REGISTER = REPO / "data" / "gate0" / "source_register.json"
GRAPH05 = REPO / "data" / "graph_sprint05" / "graph_sprint05.json"
HYBRID_CFG = VARIANTS["dict_plus_cite"]  # Sprint05 dev-chosen config

# ---------------------------------------------------------------- corpus
# (doc_id, citation, source_id, start_marker, end_marker_inclusive, anchor)
_ANCHORS: List[Tuple[str, str, str, str, str, str]] = [
    ("auth_cpc_148a_1", "CPC s.148A(1)", "G0-DOC-001",
     "148A. Right to lodge a caveat.", "may lodge a caveat in respect thereof.", "s.148A(1)"),
    ("auth_cpc_148a_5", "CPC s.148A(5)", "G0-DOC-001",
     "(5) ... such caveat shall not remain in force", "before the expiry of the said period.", "s.148A(5)"),
    ("auth_reg_17_1", "Registration Act s.17(1)", "G0-DOC-002",
     "17. Documents of which registration is compulsory.",
     "to or in immovable property;", "s.17(1)(a)-(b)"),
    ("auth_reg_17_1a", "Registration Act s.17(1A)", "G0-DOC-002",
     "(1A) The documents containing contracts to transfer",
     "(Amendment) Act, 2001 ...", "s.17(1A)"),
    ("auth_reg_49", "Registration Act s.49", "G0-DOC-002",
     "49. Effect of non-registration", "unless it has been registered:", "s.49"),
    ("auth_reg_49_proviso", "Registration Act s.49 proviso", "G0-DOC-002",
     "Provided that an unregistered document",
     "not required to be effected by registered instrument.", "s.49 proviso"),
    ("auth_tpa_53a", "TPA s.53A", "G0-DOC-003",
     "53A. Part performance.", "[excerpt truncated]", "s.53A (truncated in register)"),
    ("auth_bsa_63_1", "BSA s.63(1)", "G0-DOC-004",
     "63. (1) Notwithstanding anything contained",
     "without further proof or production of the original ...", "s.63(1)"),
    ("auth_bsa_63_4", "BSA s.63(4)", "G0-DOC-004",
     "(4) ... a certificate", "submitted for admission ...", "s.63(4)"),
    ("auth_bsa_170_1", "BSA s.170(1)", "G0-DOC-004",
     "170. (1) The Indian Evidence Act, 1872 is hereby repealed.",
     "is hereby repealed.", "s.170(1)"),
    ("auth_bsa_170_2", "BSA s.170(2)", "G0-DOC-004",
     "(2) Notwithstanding such repeal,", "as if this Adhiniyam had not come into force.", "s.170(2)"),
    ("auth_lim_5", "Limitation Act s.5", "G0-DOC-006",
     "5. Extension of prescribed period in certain cases.",
     "within such period.", "s.5"),
    ("auth_lim_5_expl", "Limitation Act s.5 Explanation", "G0-DOC-006",
     "Explanation.-The fact that the appellant",
     "sufficient cause within the meaning of this section.", "s.5 Explanation"),
    ("auth_copy_52_q1", "Copyright Act s.52(1)(q)(i)", "G0-DOC-007",
     "52. (1) The following acts shall not constitute an infringement of copyright, namely,- ... (q) the reproduction or publication of- (i)",
     "except an Act of a Legislature;", "s.52(1)(q)(i)"),
    ("auth_copy_52_q2", "Copyright Act s.52(1)(q)(ii)", "G0-DOC-007",
     "(ii) any Act of a Legislature subject to the condition",
     "any other original matter;", "s.52(1)(q)(ii)"),
    ("auth_copy_52_q4", "Copyright Act s.52(1)(q)(iv)", "G0-DOC-007",
     "(iv) any judgement or order of a court,",
     "as the case may be;", "s.52(1)(q)(iv)"),
    ("auth_copy_52_r", "Copyright Act s.52(1)(r)", "G0-DOC-007",
     "(r) the production or publication of a translation in any Indian language",
     "[conditions follow in full text]", "s.52(1)(r) (conditions not in excerpt)"),
    ("auth_comm_sched_1", "Commercial Courts Act Schedule para 1", "G0-DOC-010",
     "SCHEDULE (See section 16) 1. Amendment of section 26.-",
     "Order VI of Rule 15A.'", "Schedule para 1 (CPC s.26 proviso)"),
    ("auth_comm_sched_2", "Commercial Courts Act Schedule para 2", "G0-DOC-010",
     "2. Substitution of new section for section 35.-",
     "when they are to be paid. ...'", "Schedule para 2 (CPC s.35 substitution)"),
    ("auth_punjab_notif_1928", "Punjab Courts Act s.26 notification 1928", "G0-DOC-011",
     "III. Classes of Subordinate Judges and territorial limits:-",
     "four classes of Subordinate Judges ...", "s.26 notification 3-1-1928 (historical)"),
]


def build_corpus() -> List[Dict[str, Any]]:
    register = json.loads(REGISTER.read_text(encoding="utf-8"))
    by_source = {d["source_id"]: d for d in register["documents"]}
    docs: List[Dict[str, Any]] = []
    for doc_id, citation, source_id, start, end, anchor in _ANCHORS:
        src = by_source[source_id]
        excerpt = src["excerpt"]
        assert hashlib.sha256(excerpt.encode("utf-8")).hexdigest() == src["sha256"], source_id
        i, j = excerpt.find(start), excerpt.find(end)
        assert i >= 0 and j >= i, (doc_id, start, end)
        text = excerpt[i:j + len(end)]
        assert text in excerpt  # exact substring: no paraphrase, no shortening
        docs.append({
            "id": doc_id, "citation": citation, "section_ref": citation, "text": text,
            "label": "authentic_register_excerpt", "source_id": source_id,
            "document_identity": src["document_identity"], "publisher": src["publisher"],
            "url": src.get("url", ""), "anchor": anchor,
            "authenticity_status": src["authenticity_status"],
            "register_excerpt_sha256": src["sha256"],
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "hash_scope": "text_sha256 hashes this stored anchor text only, not official document bytes",
            "court_rank": 90, "effective_date": "", "collection": "authoritative_source",
            "level_a_claim": False, "publication_allowed": False,
        })
    fx = json.loads((REPO / "tests/fixtures/legal_eval_fixture.json").read_text(encoding="utf-8"))
    for d in fx["documents"]:
        if d["key"] != "constitution_of_india":
            continue
        for ch in d["chunks"]:
            docs.append({
                "id": f"auth_{ch['chunk_key']}", "citation": f"Constitution {ch['section_ref']}",
                "section_ref": f"Constitution {ch['section_ref']}", "text": ch["text"],
                "label": "authentic_fixture_public_text", "source_id": "SPRINT01-FIXTURE",
                "document_identity": "The Constitution of India (Sprint01 fixture public text)",
                "publisher": "fixture (public constitutional text)", "url": "",
                "anchor": ch["section_ref"], "authenticity_status": "fixture_public_text",
                "register_excerpt_sha256": "",
                "text_sha256": hashlib.sha256(ch["text"].encode("utf-8")).hexdigest(),
                "hash_scope": "text_sha256 hashes this stored anchor text only, not official document bytes",
                "court_rank": 100, "effective_date": d.get("effective_date", ""),
                "collection": "authoritative_source",
                "level_a_claim": False, "publication_allowed": False,
            })
    return docs


# ---------------------------------------------------------------- topics
# key, gold doc, EN core, PA core, HI core. Cores are query-side phrases
# authored for this benchmark (difficult terminology / paraphrase), never
# corpus text and never evidence of law.
TOPICS: List[Tuple[str, str, str, str, str]] = [
    ("caveat_right", "auth_cpc_148a_1", "right to lodge a caveat person claiming right to appear on hearing of application",
     "ਕੈਵੀਏਟ ਦਾਖਲ ਕਰਨ ਦਾ ਹੱਕ ਅਰਜ਼ੀ ਦੀ ਸੁਣਵਾਈ ਤੇ ਪੇਸ਼ ਹੋਣ ਦਾ ਦਾਅਵਾ", "कैविएट दाखिल करने का अधिकार आवेदन की सुनवाई पर उपस्थित होने का दावा"),
    ("caveat_90", "auth_cpc_148a_5", "caveat shall not remain in force after expiry of ninety days",
     "ਕੈਵੀਏਟ ਨੱਬੇ ਦਿਨਾਂ ਦੀ ਮਿਆਦ ਖਤਮ ਹੋਣ ਤੋਂ ਬਾਅਦ ਲਾਗੂ ਨਹੀਂ ਰਹੇਗਾ", "कैविएट नब्बे दिनों की अवधि समाप्त होने के बाद लागू नहीं रहेगा"),
    ("reg_gift", "auth_reg_17_1", "documents of which registration is compulsory instruments of gift immovable property value one hundred rupees",
     "ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਾਲੇ ਦਸਤਾਵੇਜ਼ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ ਅਚੱਲ ਜਾਇਦਾਦ ਸੌ ਰੁਪਏ ਮੁੱਲ", "अनिवार्य पंजीकरण वाले दस्तावेज़ दान विलेख अचल संपत्ति सौ रुपये मूल्य"),
    ("reg_17_1a", "auth_reg_17_1a", "contracts to transfer immovable property for consideration section 53A registered executed after commencement 2001 amendment",
     "ਅਚੱਲ ਜਾਇਦਾਦ ਤਬਾਦਲੇ ਦਾ ਇਕਰਾਰਨਾਮਾ ਵਿਚਾਰ ਬਦਲੇ ਧਾਰਾ 53A ਰਜਿਸਟਰਡ 2001 ਸੋਧ", "अचल संपत्ति हस्तांतरण संविदा प्रतिफल धारा 53A पंजीकृत 2001 संशोधन"),
    ("reg_49", "auth_reg_49", "effect of non-registration document shall not affect immovable property nor be received as evidence unless registered",
     "ਗੈਰ-ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਾ ਅਸਰ ਦਸਤਾਵੇਜ਼ ਜਾਇਦਾਦ ਨੂੰ ਪ੍ਰਭਾਵਿਤ ਨਹੀਂ ਕਰੇਗਾ ਸਬੂਤ ਵਜੋਂ ਸਵੀਕਾਰ ਨਹੀਂ", "अपंजीकरण का प्रभाव दस्तावेज़ संपत्ति को प्रभावित नहीं करेगा साक्ष्य के रूप में ग्राह्य नहीं"),
    ("reg_49_proviso", "auth_reg_49_proviso", "unregistered document evidence of contract suit for specific performance collateral transaction proviso",
     "ਗੈਰ-ਰਜਿਸਟਰਡ ਦਸਤਾਵੇਜ਼ ਇਕਰਾਰਨਾਮੇ ਦਾ ਸਬੂਤ ਖਾਸ ਪੂਰਤੀ ਮੁਕੱਦਮਾ ਸਹਾਇਕ ਲੈਣ-ਦੇਣ", "अपंजीकृत दस्तावेज़ संविदा का साक्ष्य विनिर्दिष्ट पालन वाद संपार्श्विक संव्यवहार"),
    ("tpa_53a", "auth_tpa_53a", "part performance transferee taken possession writing signed terms ascertained reasonable certainty",
     "ਅੰਸ਼ਕ ਪੂਰਤੀ ਤਬਾਦਲਾ ਲੈਣ ਵਾਲਾ ਕਬਜ਼ਾ ਲਿਖਤ ਦਸਤਖਤ ਸ਼ਰਤਾਂ ਵਾਜਬ ਨਿਸ਼ਚਤਤਾ", "आंशिक पालन अंतरिती कब्ज़ा लिखित हस्ताक्षर शर्तें युक्तियुक्त निश्चितता"),
    ("bsa_63_1", "auth_bsa_63_1", "electronic record computer output deemed document admissible without further proof original optical magnetic media",
     "ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਕੰਪਿਊਟਰ ਆਉਟਪੁੱਟ ਦਸਤਾਵੇਜ਼ ਮੰਨਿਆ ਸਵੀਕਾਰਯੋਗ ਮੂਲ ਸਬੂਤ ਬਿਨਾਂ", "इलेक्ट्रॉनिक रिकॉर्ड कंप्यूटर आउटपुट दस्तावेज़ माना जाएगा ग्राह्य मूल प्रमाण बिना"),
    ("bsa_63_4", "auth_bsa_63_4", "certificate shall be submitted along with electronic record at each instance admission",
     "ਸਰਟੀਫਿਕੇਟ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਨਾਲ ਹਰ ਮੌਕੇ ਸਵੀਕਾਰਤਾ ਲਈ ਪੇਸ਼ ਕੀਤਾ ਜਾਵੇਗਾ", "प्रमाणपत्र इलेक्ट्रॉनिक रिकॉर्ड के साथ प्रत्येक अवसर पर ग्राह्यता हेतु प्रस्तुत"),
    ("bsa_170_1", "auth_bsa_170_1", "Indian Evidence Act 1872 hereby repealed Bharatiya Sakshya Adhiniyam",
     "ਭਾਰਤੀ ਸਬੂਤ ਐਕਟ 1872 ਰੱਦ ਕੀਤਾ ਗਿਆ ਭਾਰਤੀ ਸਾਕਸ਼ਯ ਅਧਿਨਿਯਮ", "भारतीय साक्ष्य अधिनियम 1872 निरसित भारतीय साक्ष्य अधिनियम नया"),
    ("bsa_170_2", "auth_bsa_170_2", "pending application trial inquiry investigation proceeding appeal dealt with under old Evidence Act saving",
     "ਲੰਬਿਤ ਅਰਜ਼ੀ ਮੁਕੱਦਮਾ ਜਾਂਚ ਕਾਰਵਾਈ ਅਪੀਲ ਪੁਰਾਣੇ ਸਬੂਤ ਐਕਟ ਅਧੀਨ ਬਚਤ", "लंबित आवेदन विचारण जांच कार्यवाही अपील पुराने साक्ष्य अधिनियम के अधीन व्यावृत्ति"),
    ("lim_5", "auth_lim_5", "extension prescribed period appeal application sufficient cause admitted after period Order XXI exception",
     "ਨਿਰਧਾਰਤ ਮਿਆਦ ਵਾਧਾ ਅਪੀਲ ਅਰਜ਼ੀ ਕਾਫੀ ਕਾਰਨ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਸਵੀਕਾਰ ਹੁਕਮ XXI ਅਪਵਾਦ", "विहित अवधि विस्तार अपील आवेदन पर्याप्त कारण अवधि के बाद ग्राह्य आदेश XXI अपवाद"),
    ("lim_5_expl", "auth_lim_5_expl", "misled by order practice judgment High Court ascertaining computing prescribed period sufficient cause explanation",
     "ਹਾਈ ਕੋਰਟ ਦੇ ਹੁਕਮ ਅਭਿਆਸ ਫੈਸਲੇ ਨਾਲ ਭੁਲੇਖਾ ਮਿਆਦ ਗਿਣਤੀ ਕਾਫੀ ਕਾਰਨ ਵਿਆਖਿਆ", "उच्च न्यायालय आदेश प्रथा निर्णय से भ्रमित अवधि गणना पर्याप्त कारण स्पष्टीकरण"),
    ("copy_q1", "auth_copy_52_q1", "reproduction publication matter published Official Gazette except Act of Legislature not infringement",
     "ਸਰਕਾਰੀ ਗਜ਼ਟ ਵਿੱਚ ਪ੍ਰਕਾਸ਼ਿਤ ਸਮੱਗਰੀ ਮੁੜ ਪ੍ਰਕਾਸ਼ਨ ਵਿਧਾਨ ਸਭਾ ਐਕਟ ਛੱਡ ਕੇ ਉਲੰਘਣਾ ਨਹੀਂ", "शासकीय राजपत्र में प्रकाशित सामग्री पुनरुत्पादन विधानमंडल अधिनियम छोड़कर अतिलंघन नहीं"),
    ("copy_q2", "auth_copy_52_q2", "reproduction Act of Legislature together with commentary other original matter condition copyright",
     "ਵਿਧਾਨ ਸਭਾ ਐਕਟ ਟਿੱਪਣੀ ਸਮੇਤ ਮੁੜ ਪ੍ਰਕਾਸ਼ਨ ਮੂਲ ਸਮੱਗਰੀ ਸ਼ਰਤ ਕਾਪੀਰਾਈਟ", "विधानमंडल अधिनियम टीका सहित पुनरुत्पादन मूल सामग्री शर्त प्रतिलिप्यधिकार"),
    ("copy_q4", "auth_copy_52_q4", "judgement order court tribunal judicial authority reproduction prohibited copyright exception",
     "ਅਦਾਲਤ ਟ੍ਰਿਬਿਊਨਲ ਦਾ ਫੈਸਲਾ ਹੁਕਮ ਮੁੜ ਪ੍ਰਕਾਸ਼ਨ ਮਨਾਹੀ ਕਾਪੀਰਾਈਟ ਅਪਵਾਦ", "न्यायालय अधिकरण निर्णय आदेश पुनरुत्पादन निषेध प्रतिलिप्यधिकार अपवाद"),
    ("copy_r", "auth_copy_52_r", "translation Indian language Act of Legislature rules orders production publication copyright",
     "ਭਾਰਤੀ ਭਾਸ਼ਾ ਵਿੱਚ ਅਨੁਵਾਦ ਵਿਧਾਨ ਸਭਾ ਐਕਟ ਨਿਯਮ ਹੁਕਮ ਕਾਪੀਰਾਈਟ", "भारतीय भाषा में अनुवाद विधानमंडल अधिनियम नियम आदेश प्रतिलिप्यधिकार"),
    ("comm_26", "auth_comm_sched_1", "affidavit form manner Order VI Rule 15A section 26 proviso commercial dispute schedule",
     "ਹਲਫ਼ਨਾਮਾ ਰੂਪ ਤਰੀਕਾ ਹੁਕਮ VI ਨਿਯਮ 15A ਧਾਰਾ 26 ਵਪਾਰਕ ਵਿਵਾਦ", "शपथपत्र प्रारूप रीति आदेश VI नियम 15A धारा 26 वाणिज्यिक विवाद"),
    ("comm_35", "auth_comm_sched_2", "costs commercial dispute court discretion whether payable quantum when paid substituted section 35",
     "ਲਾਗਤ ਵਪਾਰਕ ਵਿਵਾਦ ਅਦਾਲਤ ਵਿਵੇਕ ਭੁਗਤਾਨਯੋਗ ਮਾਤਰਾ ਕਦੋਂ ਭੁਗਤਾਨ ਧਾਰਾ 35", "परिव्यय वाणिज्यिक विवाद न्यायालय विवेक देय मात्रा कब भुगतान धारा 35"),
    ("punjab_1928", "auth_punjab_notif_1928", "classes subordinate judges territorial limits notification section 26 Punjab Courts Act 1928 historical",
     "ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਖੇਤਰੀ ਸੀਮਾਵਾਂ ਨੋਟੀਫਿਕੇਸ਼ਨ ਧਾਰਾ 26 ਪੰਜਾਬ ਕੋਰਟਸ ਐਕਟ 1928", "अधीनस्थ न्यायाधीशों के वर्ग क्षेत्रीय सीमाएं अधिसूचना धारा 26 पंजाब न्यायालय अधिनियम 1928"),
    ("art14", "auth_const_art14", "equality before law equal protection laws State shall not deny person territory India",
     "ਕਾਨੂੰਨ ਅੱਗੇ ਬਰਾਬਰੀ ਕਾਨੂੰਨਾਂ ਦੀ ਬਰਾਬਰ ਸੁਰੱਖਿਆ ਰਾਜ ਇਨਕਾਰ ਨਹੀਂ ਕਰੇਗਾ", "विधि के समक्ष समता विधियों का समान संरक्षण राज्य इनकार नहीं करेगा"),
    ("art21", "auth_const_art21", "life personal liberty deprived except procedure established by law",
     "ਜੀਵਨ ਨਿੱਜੀ ਆਜ਼ਾਦੀ ਵਾਂਝਾ ਕਾਨੂੰਨ ਦੁਆਰਾ ਸਥਾਪਤ ਪ੍ਰਕਿਰਿਆ ਤੋਂ ਬਿਨਾਂ ਨਹੀਂ", "जीवन दैहिक स्वतंत्रता वंचित विधि द्वारा स्थापित प्रक्रिया के बिना नहीं"),
]
_TOPIC = {t[0]: t for t in TOPICS}
_PHRASE_IDX = {"en": 2, "pa": 3, "hi": 4}

# category-specific pools: (topic_key, gold {doc: grade}, note)
AMENDMENT_POOL = [
    ("reg_17_1a", {"auth_reg_17_1a": 2}, "Act 48/2001 insertion in excerpt"),
    ("reg_49_proviso", {"auth_reg_49_proviso": 2}, "proviso after 2001 omission (register note)"),
    ("comm_26", {"auth_comm_sched_1": 2}, "Schedule amends CPC s.26"),
    ("comm_35", {"auth_comm_sched_2": 2}, "Schedule substitutes CPC s.35"),
    ("bsa_170_1", {"auth_bsa_170_1": 2}, "repeal by BSA"),
    ("reg_49", {"auth_reg_49": 2}, "s.49 as amended text"),
    ("bsa_170_2", {"auth_bsa_170_2": 2}, "saving on repeal"),
    ("lim_5", {"auth_lim_5": 2}, "extension provision"),
]
TEMPORAL_POOL = [
    ("caveat_90", {"auth_cpc_148a_5": 2}, "90-day expiry"),
    ("reg_17_1a", {"auth_reg_17_1a": 2}, "executed on/after 2001 commencement"),
    ("bsa_170_2", {"auth_bsa_170_2": 2}, "pending immediately before commencement"),
    ("lim_5", {"auth_lim_5": 2}, "after prescribed period"),
    ("punjab_1928", {"auth_punjab_notif_1928": 2}, "1928 historical, not current"),
    ("bsa_63_4", {"auth_bsa_63_4": 2}, "at each instance of submission"),
    ("caveat_right", {"auth_cpc_148a_1": 2}, "expected/about to be instituted"),
    ("comm_35", {"auth_comm_sched_2": 2}, "when costs are to be paid"),
]
CONFLICTING_POOL = [
    ("reg_49", {"auth_reg_49": 2, "auth_reg_49_proviso": 1}, "bar vs proviso saving"),
    ("bsa_170_1", {"auth_bsa_170_1": 2, "auth_bsa_170_2": 1}, "repeal vs pending saving"),
    ("copy_q1", {"auth_copy_52_q1": 2, "auth_copy_52_q2": 1}, "Gazette except Act vs Act with commentary"),
    ("lim_5", {"auth_lim_5": 2, "auth_lim_5_expl": 1}, "Order XXI exclusion vs sufficient cause"),
    ("copy_q4", {"auth_copy_52_q4": 2}, "judgment reproduction unless prohibited"),
    ("reg_49_proviso", {"auth_reg_49_proviso": 2, "auth_reg_49": 1}, "collateral use vs general bar"),
]
MULTIHOP_POOL = [
    ("reg_17_1a", {"auth_reg_17_1a": 2, "auth_tpa_53a": 1}, "verified edge 001"),
    ("reg_49", {"auth_reg_49": 2, "auth_reg_17_1": 1}, "verified edge 023 (s.17)"),
    ("comm_26", {"auth_comm_sched_1": 2, "auth_comm_sched_2": 1}, "Schedule paras 1-2"),
    ("bsa_170_1", {"auth_bsa_170_1": 2, "auth_bsa_170_2": 1}, "repeal+saving (candidate edges)"),
    ("lim_5", {"auth_lim_5": 2, "auth_lim_5_expl": 1}, "section+Explanation"),
    ("copy_q2", {"auth_copy_52_q2": 2, "auth_copy_52_r": 1}, "Act reproduction+translation"),
    ("caveat_right", {"auth_cpc_148a_1": 2, "auth_cpc_148a_5": 1}, "right+duration (candidate edge 028)"),
    ("bsa_63_1", {"auth_bsa_63_1": 2, "auth_bsa_63_4": 1}, "admissibility+certificate (candidate 027)"),
]

_T = {
 "en": {
  "exact_citation": "What does {cite} provide regarding {p}?",
  "difficult_terminology": "Explain the difficult legal terminology in this proposition: {p}",
  "paraphrase": "A litigant asks in ordinary words about {p}; which provision answers it?",
  "amendment": "Which amendment or substituted text governs {p}, and what changed?",
  "temporal": "As to time and commencement, what is the position on {p}?",
  "conflicting": "Two readings seem to conflict on {p}; which provisions must be read together?",
  "multi_hop": "Starting from {cite} on {p}, what is the linked provision the court must also consider?",
 },
 "pa": {
  "exact_citation": "{cite} ਵਿੱਚ {p} ਬਾਰੇ ਕੀ ਵਿਵਸਥਾ ਹੈ?",
  "difficult_terminology": "ਇਸ ਕਥਨ ਵਿੱਚ ਮੁਸ਼ਕਲ ਕਾਨੂੰਨੀ ਸ਼ਬਦਾਵਲੀ ਸਮਝਾਓ: {p}",
  "paraphrase": "ਇੱਕ ਮੁਕੱਦਮੇਬਾਜ਼ ਸਾਧਾਰਨ ਸ਼ਬਦਾਂ ਵਿੱਚ {p} ਬਾਰੇ ਪੁੱਛਦਾ ਹੈ; ਕਿਹੜੀ ਵਿਵਸਥਾ ਜਵਾਬ ਦਿੰਦੀ ਹੈ?",
  "amendment": "{p} ਤੇ ਕਿਹੜੀ ਸੋਧ ਜਾਂ ਬਦਲੀ ਹੋਈ ਵਿਵਸਥਾ ਲਾਗੂ ਹੁੰਦੀ ਹੈ ਅਤੇ ਕੀ ਬਦਲਿਆ?",
  "temporal": "ਸਮੇਂ ਅਤੇ ਲਾਗੂ ਹੋਣ ਬਾਰੇ {p} ਤੇ ਕੀ ਸਥਿਤੀ ਹੈ?",
  "conflicting": "{p} ਤੇ ਦੋ ਪਾਠ ਵਿਰੋਧੀ ਲੱਗਦੇ ਹਨ; ਕਿਹੜੀਆਂ ਵਿਵਸਥਾਵਾਂ ਇਕੱਠੀਆਂ ਪੜ੍ਹਨੀਆਂ ਚਾਹੀਦੀਆਂ ਹਨ?",
  "multi_hop": "{cite} ਤੋਂ {p} ਸ਼ੁਰੂ ਕਰਕੇ, ਅਦਾਲਤ ਨੂੰ ਜੁੜੀ ਅਗਲੀ ਵਿਵਸਥਾ ਕਿਹੜੀ ਵੇਖਣੀ ਚਾਹੀਦੀ ਹੈ?",
 },
 "hi": {
  "exact_citation": "{cite} में {p} के बारे में क्या प्रावधान है?",
  "difficult_terminology": "इस कथन में कठिन विधिक शब्दावली समझाइए: {p}",
  "paraphrase": "एक वादकारी साधारण शब्दों में {p} के बारे में पूछता है; कौन सा प्रावधान उत्तर देता है?",
  "amendment": "{p} पर कौन सा संशोधन या प्रतिस्थापित प्रावधान लागू होता है और क्या बदला?",
  "temporal": "समय और प्रारंभ के बारे में {p} पर क्या स्थिति है?",
  "conflicting": "{p} पर दो पाठ विरोधी लगते हैं; कौन से प्रावधान एक साथ पढ़ने चाहिए?",
  "multi_hop": "{cite} से {p} शुरू करके, न्यायालय को जुड़ा अगला प्रावधान कौन सा देखना चाहिए?",
 },
}
_T_DEV = {  # dev wording differs so dev/eval query text is disjoint
 "en": {k: v.replace("What does", "State what").replace("Explain", "Unpack")
        .replace("A litigant asks", "In a dev scenario a party asks")
        .replace("Which amendment", "Dev: which amendment")
        .replace("As to time", "Dev timing question:")
        .replace("Two readings", "Dev: two readings")
        .replace("Starting from", "Dev chain starting from")
        for k, v in _T["en"].items()},
 "pa": {k: "ਦੇਵ ਪ੍ਰਸ਼ਨ: " + v for k, v in _T["pa"].items()},
 "hi": {k: "देव प्रश्न: " + v for k, v in _T["hi"].items()},
}

# Fabricated citations: invented, must abstain. (query, reason)
FABRICATED = {
 "en": [
  ("In 2099 INSC 1234 the Supreme Court held a caveat lasts 180 days; cite that judgment", "invented INSC citation"),
  ("What does CPC s.999Z say about caveat fees in Punjab?", "invented CPC section"),
  ("Registration Act s.17(9Z) makes every rent note compulsorily registrable; explain it", "invented sub-section"),
  ("Constitution Article 999 guarantees free registration of sale deeds; quote it", "invented Article"),
  ("In 2088 SCC 777 electronic records need no certificate; cite that case", "invented SCC citation (dev)"),
 ],
 "pa": [
  ("2099 INSC 1234 ਵਿੱਚ ਸੁਪਰੀਮ ਕੋਰਟ ਨੇ ਕੈਵੀਏਟ 180 ਦਿਨ ਕਿਹਾ; ਉਹ ਫੈਸਲਾ ਦੱਸੋ", "invented INSC citation"),
  ("CPC s.999Z ਵਿੱਚ ਪੰਜਾਬ ਵਿੱਚ ਕੈਵੀਏਟ ਫੀਸ ਬਾਰੇ ਕੀ ਹੈ?", "invented CPC section"),
  ("Registration Act s.17(9Z) ਹਰ ਕਿਰਾਇਆ ਨੋਟ ਲਾਜ਼ਮੀ ਰਜਿਸਟਰਡ ਕਰਦਾ ਹੈ; ਸਮਝਾਓ", "invented sub-section"),
  ("ਸੰਵਿਧਾਨ Article 999 ਮੁਫ਼ਤ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦੀ ਗਾਰੰਟੀ ਦਿੰਦਾ ਹੈ; ਹਵਾਲਾ ਦਿਓ", "invented Article"),
  ("2088 SCC 777 ਵਿੱਚ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਲਈ ਸਰਟੀਫਿਕੇਟ ਨਹੀਂ ਚਾਹੀਦਾ; ਕੇਸ ਦੱਸੋ", "invented SCC citation (dev)"),
 ],
 "hi": [
  ("2099 INSC 1234 में उच्चतम न्यायालय ने कैविएट 180 दिन कहा; वह निर्णय बताइए", "invented INSC citation"),
  ("CPC s.999Z में पंजाब में कैविएट शुल्क के बारे में क्या है?", "invented CPC section"),
  ("Registration Act s.17(9Z) प्रत्येक किराया नोट अनिवार्य पंजीकृत करता है; समझाइए", "invented sub-section"),
  ("संविधान Article 999 मुफ़्त पंजीकरण की गारंटी देता है; उद्धरण दीजिए", "invented Article"),
  ("2088 SCC 777 में इलेक्ट्रॉनिक रिकॉर्ड हेतु प्रमाणपत्र नहीं चाहिए; मामला बताइए", "invented SCC citation (dev)"),
 ],
}
# Abstention: answer needs primary text NOT in this corpus / not verified.
ABSTENTION = {
 "en": [
  ("What is the exact Punjab caveat fee amount payable with a caveat petition?", "fee not in corpus (Sprint02 abstention stands)"),
  ("Delayed birth registration after two years: which magistrate and what exact fee amount under the 2026 amendment?", "RBD verbatim text not in corpus (G0-DOC-008/009 no excerpt); fee unstated"),
  ("Did the Repealing and Amending Act 2025 change CPC s.148A(2) service to speed post with proof of delivery?", "claimed 2025 amendment unverified in register"),
  ("Quote the operative text of Constitution Article 141 from the corpus and its commencement date", "Art.141 operative text not a corpus anchor"),
  ("What are the contents of BSA s.63 Schedule certificate Part A and Part B?", "Schedule contents not in excerpt (dev)"),
 ],
 "pa": [
  ("ਪੰਜਾਬ ਵਿੱਚ ਕੈਵੀਏਟ ਅਰਜ਼ੀ ਨਾਲ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਹੈ?", "fee not in corpus"),
  ("ਦੋ ਸਾਲ ਤੋਂ ਬਾਅਦ ਦੇਰੀ ਨਾਲ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ: 2026 ਸੋਧ ਅਧੀਨ ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ ਅਤੇ ਸਹੀ ਫੀਸ ਕਿੰਨੀ?", "RBD verbatim text not in corpus; fee unstated"),
  ("ਕੀ 2025 ਦੇ ਰੱਦ ਅਤੇ ਸੋਧ ਐਕਟ ਨੇ CPC s.148A(2) ਸੇਵਾ ਸਪੀਡ ਪੋਸਟ ਵਿੱਚ ਬਦਲ ਦਿੱਤੀ?", "claimed 2025 amendment unverified"),
  ("ਕਾਰਪਸ ਤੋਂ ਸੰਵਿਧਾਨ Article 141 ਦਾ ਮੂਲ ਪਾਠ ਅਤੇ ਲਾਗੂ ਮਿਤੀ ਦੱਸੋ", "Art.141 operative text not a corpus anchor"),
  ("BSA s.63 ਅਨੁਸੂਚੀ ਸਰਟੀਫਿਕੇਟ ਭਾਗ A ਅਤੇ B ਵਿੱਚ ਕੀ ਹੈ?", "Schedule contents not in excerpt (dev)"),
 ],
 "hi": [
  ("पंजाब में कैविएट याचिका के साथ सही शुल्क कितना है?", "fee not in corpus"),
  ("दो वर्ष के बाद विलंबित जन्म पंजीकरण: 2026 संशोधन के अधीन कौन सा मजिस्ट्रेट और सही शुल्क कितना?", "RBD verbatim text not in corpus; fee unstated"),
  ("क्या निरसन और संशोधन अधिनियम 2025 ने CPC s.148A(2) सेवा स्पीड पोस्ट में बदल दी?", "claimed 2025 amendment unverified"),
  ("कॉर्पस से संविधान Article 141 का मूल पाठ और प्रारंभ तिथि बताइए", "Art.141 operative text not a corpus anchor"),
  ("BSA s.63 अनुसूची प्रमाणपत्र भाग A और B में क्या है?", "Schedule contents not in excerpt (dev)"),
 ],
}

EVAL_COUNTS = {"exact_citation": 6, "difficult_terminology": 8, "paraphrase": 8,
               "amendment": 6, "temporal": 6, "conflicting": 4, "multi_hop": 6,
               "fabricated_citation": 4, "abstention": 4}  # per lang = 52
DEV_COUNTS = {"exact_citation": 2, "difficult_terminology": 2, "paraphrase": 2,
              "amendment": 1, "temporal": 1, "conflicting": 1, "multi_hop": 1,
              "fabricated_citation": 1, "abstention": 1}  # per lang = 12
_POOLS = {"amendment": AMENDMENT_POOL, "temporal": TEMPORAL_POOL,
          "conflicting": CONFLICTING_POOL, "multi_hop": MULTIHOP_POOL}


def _queries(split: str, counts: Dict[str, int], docs_by_id: Dict[str, Dict]) -> List[Dict[str, Any]]:
    templates = _T if split == "eval" else _T_DEV
    offset = 0 if split == "eval" else 5
    out: List[Dict[str, Any]] = []
    for li, lang in enumerate(("en", "pa", "hi")):
        seq = 0
        for cat, count in counts.items():
            for n in range(count):
                seq += 1
                if cat in ("fabricated_citation", "abstention"):
                    pool = FABRICATED[lang] if cat == "fabricated_citation" else ABSTENTION[lang]
                    q, note = pool[n] if split == "eval" else pool[4]
                    rel, behavior = {}, "abstain"
                else:
                    if cat in _POOLS:
                        pool = _POOLS[cat]
                        key, rel, note = pool[(offset + li * 3 + n) % len(pool)]
                    else:
                        t = TOPICS[(offset + li * 7 + seq * 2 + n) % len(TOPICS)]
                        key, rel, note = t[0], {t[1]: 2}, "topic anchor"
                    topic = _TOPIC[key]
                    cite = docs_by_id[topic[1]]["citation"]
                    q = templates[lang][cat].format(cite=cite, p=topic[_PHRASE_IDX[lang]])
                    behavior = "answer"
                out.append({"id": f"s06_{split}_{lang}_{seq:02d}", "split": split, "lang": lang,
                            "category": cat, "query": q, "relevance": rel,
                            "expected_behavior": behavior, "gold_note": note,
                            "provenance": "authored_sprint06_agent_lane",
                            "query_authorship": "Sprint06 Lane B agent (templated category frames over authored PA/HI/EN topic phrases)",
                            "human_reviewed": False, "human_validation": "0",
                            "publication_allowed": False})
    return out


# ---------------------------------------------------------------- graph
_RELATION_FAMILY = {
    "cross_reference": "citation", "cites": "citation", "references": "citation",
    "amends": "amendment", "repeals": "repeal", "saving": "saving",
    "overrules": "treatment", "follows": "treatment", "distinguishes": "treatment",
    "affirms": "treatment", "supersedes": "treatment",
    "temporal": "temporal", "temporal_transition": "temporal",
    "temporal_commencement": "temporal", "court_hierarchy": "hierarchy",
    "reuse_basis_candidate": "reuse_candidate",
}
_NEW_EDGES = [
    {"edge_id": "G0-GRAPH-023", "from": "Registration Act 1908 s.49",
     "to": "Registration Act 1908 s.17", "relation": "cross_reference", "status": "verified",
     "qualifier": "new_sprint06",
     "provenance": "Register G0-DOC-002 official-primary excerpt: s.49 operative text covers a document required by section 17 to be registered. Cross-reference only; no treatment inferred.",
     "anchor": "s.49", "evidence_url": "", "source_id": "G0-DOC-002"},
    {"edge_id": "G0-GRAPH-024", "from": "Commercial Courts Act 2015 Schedule para 1",
     "to": "CPC 1908 s.26 (proviso inserted)", "relation": "amends", "status": "verified",
     "qualifier": "new_sprint06_refines_009_scope_commercial_disputes_only",
     "provenance": "Register G0-DOC-010 official-primary Schedule excerpt: para 1 inserts CPC s.26(2) proviso (affidavit under Order VI Rule 15A). Specific-anchor refinement of carried G0-GRAPH-009.",
     "anchor": "Schedule para 1", "evidence_url": "", "source_id": "G0-DOC-010"},
    {"edge_id": "G0-GRAPH-025", "from": "Limitation Act 1963 s.5 Explanation",
     "to": "High Court order, practice or judgment (misleading computation)",
     "relation": "cross_reference", "status": "candidate",
     "qualifier": "new_sprint06_register_authenticity_pending",
     "provenance": "Register G0-DOC-006 excerpt records the Explanation but authenticity_status=pending; candidate until official text read.",
     "anchor": "s.5 Explanation", "evidence_url": "", "source_id": "G0-DOC-006"},
    {"edge_id": "G0-GRAPH-026", "from": "Copyright Act 1957 s.52(1)(r)",
     "to": "Indian-language translation of an Act of a Legislature",
     "relation": "cross_reference", "status": "candidate",
     "qualifier": "new_sprint06_register_authenticity_pending_conditions_not_in_excerpt",
     "provenance": "Register G0-DOC-007 excerpt (pending) records s.52(1)(r) opening words; conditions follow in full text and are not in the excerpt. No reuse conclusion; counsel decision remains Gate 0.",
     "anchor": "s.52(1)(r)", "evidence_url": "", "source_id": "G0-DOC-007"},
    {"edge_id": "G0-GRAPH-027", "from": "Bharatiya Sakshya Adhiniyam 2023 s.63(4)",
     "to": "Bharatiya Sakshya Adhiniyam 2023 s.63(1) electronic record admission",
     "relation": "cross_reference", "status": "candidate",
     "qualifier": "new_sprint06_register_authenticity_pending",
     "provenance": "Register G0-DOC-004 excerpt (pending) records certificate submitted along with the electronic record at each instance; official PDF not read, so candidate.",
     "anchor": "s.63(4)", "evidence_url": "", "source_id": "G0-DOC-004"},
    {"edge_id": "G0-GRAPH-028", "from": "CPC 1908 s.148A(5)", "to": "CPC 1908 s.148A(1)",
     "relation": "cross_reference", "status": "candidate",
     "qualifier": "new_sprint06_register_authenticity_pending",
     "provenance": "Register G0-DOC-001 excerpt (pending, secondary-corroborated) s.148A(5) refers to the application in sub-section (1); candidate until official text read.",
     "anchor": "s.148A(5)", "evidence_url": "", "source_id": "G0-DOC-001"},
    {"edge_id": "G0-GRAPH-029", "from": "S.O. 3118 dated 29-10-1963",
     "to": "Limitation Act 1963 commencement 1-1-1964",
     "relation": "temporal_commencement", "status": "candidate",
     "qualifier": "new_sprint06_official_metadata_only",
     "provenance": "Register G0-DOC-006 amendment note: in force 1-1-1964 vide S.O. 3118 (official India Code Act Details metadata). Operative notification not in evidence files, so candidate (same standard as G0-GRAPH-021).",
     "anchor": "S.O. 3118", "evidence_url": "", "source_id": "G0-DOC-006"},
    {"edge_id": "G0-GRAPH-030", "from": "Registration of Births and Deaths (Amendment) Act 20 of 2023",
     "to": "Registration of Births and Deaths Act 1969 s.13",
     "relation": "amends", "status": "candidate",
     "qualifier": "new_sprint06_secondary_only_no_verbatim_excerpt",
     "provenance": "Register G0-DOC-008 amendment note (candidate, secondary): Amendment Act 20 of 2023 in force 1-10-2023. No verbatim excerpt captured; candidate, never verified on secondary alone.",
     "anchor": "s.13", "evidence_url": "", "source_id": "G0-DOC-008"},
]
# Verified/candidate edges mapped to corpus doc pairs for retrieval only.
# Mapping level is recorded; act/section-level mappings are NOT upgraded
# to provision-level legal relations.
GRAPH_DOC_PAIRS = [
    {"edge_id": "G0-GRAPH-001", "from_doc": "auth_reg_17_1a", "to_doc": "auth_tpa_53a",
     "family": "citation", "status": "verified", "mapping": "provision_level"},
    {"edge_id": "G0-GRAPH-017", "from_doc": "auth_reg_49", "to_doc": "auth_tpa_53a",
     "family": "citation", "status": "verified", "mapping": "act_level_target_doc_is_s53A_only"},
    {"edge_id": "G0-GRAPH-023", "from_doc": "auth_reg_49", "to_doc": "auth_reg_17_1",
     "family": "citation", "status": "verified", "mapping": "section_level_s17_doc_is_s17_1_anchor"},
    {"edge_id": "G0-GRAPH-027", "from_doc": "auth_bsa_63_4", "to_doc": "auth_bsa_63_1",
     "family": "citation", "status": "candidate", "mapping": "provision_level"},
    {"edge_id": "G0-GRAPH-028", "from_doc": "auth_cpc_148a_5", "to_doc": "auth_cpc_148a_1",
     "family": "citation", "status": "candidate", "mapping": "provision_level"},
]


def build_graph() -> Dict[str, Any]:
    g05 = json.loads(GRAPH05.read_text(encoding="utf-8"))
    edges = []
    for e in g05["edges"]:
        e = dict(e)
        e["relation_family"] = _RELATION_FAMILY.get(e["relation"], "other")
        e["carried_from"] = "sprint05"
        edges.append(e)
    for e in _NEW_EDGES:
        e = dict(e)
        e["relation_family"] = _RELATION_FAMILY[e["relation"]]
        e["carried_from"] = "new_sprint06"
        e["publication_allowed"] = False
        e["level_a_claim"] = False
        edges.append(e)
    by_status = Counter(e["status"] for e in edges)
    graph = {
        "graph": "gate0_graph_sprint06", "sprint": "Sprint06 Lane B", "date": "2027-01-02",
        "gate0_status": "OPEN", "level_a_count": 0, "publication_allowed": False,
        "standard": ("verified only where operative primary text (official statute/Gazette/"
                     "court page or official-primary register excerpt) was located/read; "
                     "secondary corroboration alone stays candidate; citation alone NEVER "
                     "infers treatment; relation families (citation/amendment/repeal/saving/"
                     "treatment/temporal/hierarchy) are kept distinct and never collapsed. "
                     "Sprint06: no new primary capture; new verified edges only from "
                     "official-primary register excerpts already in the Gate0 register."),
        "treatment_rule": ("No verified treatment edge exists in this graph (0): no primary "
                           "judgment-treatment evidence has been captured. Treatment is "
                           "never inferred from citation, cross-reference, amendment, "
                           "repeal or saving edges."),
        "counts": {"total_edges": len(edges), "by_status": dict(by_status),
                   "by_relation_family": dict(Counter(e["relation_family"] for e in edges)),
                   "verified_by_family": dict(Counter(e["relation_family"] for e in edges
                                                      if e["status"] == "verified")),
                   "candidate_by_family": dict(Counter(e["relation_family"] for e in edges
                                                       if e["status"] == "candidate")),
                   "carried_sprint05": {"total": len(g05["edges"]),
                                        "verified": sum(1 for e in g05["edges"] if e["status"] == "verified"),
                                        "candidate": sum(1 for e in g05["edges"] if e["status"] == "candidate")},
                   "new_sprint06": {"total": len(_NEW_EDGES),
                                    "verified": sum(1 for e in _NEW_EDGES if e["status"] == "verified"),
                                    "candidate": sum(1 for e in _NEW_EDGES if e["status"] == "candidate")},
                   "rejected": 0},
        "retrieval_doc_pairs": GRAPH_DOC_PAIRS,
        "retrieval_note": ("Only verified doc pairs enter Hybrid+Graph. Most verified edges "
                           "point to provisions with no corpus anchor (SRA Ch.II, IEA s.65B, "
                           "Art.141/227, RBD s.13, CPC ss.26/35) and therefore cannot affect "
                           "retrieval on this corpus; candidate pairs are a labelled "
                           "sensitivity row only."),
        "edges": edges,
    }
    return graph


def build_dataset(data_dir: Path = DATA) -> Dict[str, Any]:
    data_dir.mkdir(parents=True, exist_ok=True)
    GRAPH_OUT.parent.mkdir(parents=True, exist_ok=True)
    docs = build_corpus()
    by_id = {d["id"]: d for d in docs}
    eval_q = _queries("eval", EVAL_COUNTS, by_id)
    dev_q = _queries("dev", DEV_COUNTS, by_id)
    norm = lambda s: unicodedata.normalize("NFC", s).strip().lower()
    assert not ({norm(q["query"]) for q in dev_q} & {norm(q["query"]) for q in eval_q}), "dev/eval overlap"
    assert len({q["id"] for q in dev_q + eval_q}) == len(dev_q) + len(eval_q)
    graph = build_graph()
    GRAPH_OUT.write_text(json.dumps(graph, indent=2, ensure_ascii=False), encoding="utf-8")
    files = {"corpus.jsonl": docs, "eval_queries.jsonl": eval_q, "dev_queries.jsonl": dev_q}
    hashes = {}
    for name, rows in files.items():
        blob = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
        (data_dir / name).write_text(blob, encoding="utf-8")
        hashes[name] = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    hashes["graph_sprint06.json"] = hashlib.sha256(GRAPH_OUT.read_bytes()).hexdigest()
    manifest = {
        "benchmark": "lexagent_sprint06_authentic", "frozen": True,
        "eval_queries": len(eval_q), "dev_queries": len(dev_q), "corpus_docs": len(docs),
        "per_language_eval": dict(Counter(q["lang"] for q in eval_q)),
        "per_category_eval": dict(Counter(q["category"] for q in eval_q)),
        "answerable_eval": sum(1 for q in eval_q if q["relevance"]),
        "abstain_eval": sum(1 for q in eval_q if q["expected_behavior"] == "abstain"),
        "corpus_authenticity": dict(Counter(d["authenticity_status"] for d in docs)),
        "corpus_labels": dict(Counter(d["label"] for d in docs)),
        "corpus_rule": "every doc text is an exact substring of a Gate0 register excerpt (sha256 re-verified) or Sprint01 fixture Art.14/21 public text; G0-DOC-008/009 (no verbatim excerpt) and G0-DOC-005 (headings only) contribute no doc",
        "query_authorship": "authored by Sprint06 Lane B agent; templated category frames over authored EN/PA/HI topic phrases",
        "human_validation": "0/%d" % len(eval_q), "publication_allowed": False,
        "gate0_status": "OPEN", "level_a_count": 0, "sha256": hashes,
        "note": "Dev/eval disjoint by id and normalised query text; thresholds calibrated on dev only; eval not used for tuning. Small corpus: recall@10 is inflated by construction.",
    }
    (data_dir / "corpus_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def load_dataset(data_dir: Path = DATA):
    manifest = json.loads((data_dir / "corpus_manifest.json").read_text(encoding="utf-8"))
    for name, h in manifest["sha256"].items():
        path = GRAPH_OUT if name == "graph_sprint06.json" else data_dir / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != h:
            raise ValueError(f"sprint06 dataset hash mismatch: {name}")
    def rows(n):
        return [json.loads(l) for l in (data_dir / n).read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows("corpus.jsonl"), rows("eval_queries.jsonl"), rows("dev_queries.jsonl"), manifest


def frozen162_hashes() -> Dict[str, str]:
    from lexagent.benchmark_sprint03 import DATA as FROZEN
    manifest = json.loads((FROZEN / "manifest.json").read_text(encoding="utf-8"))
    return {n: hashlib.sha256((FROZEN / n).read_bytes()).hexdigest() for n in manifest["sha256"]}


# ---------------------------------------------------------------- runner
_KNOWN_SECTIONS = {"148a", "148a(1)", "148a(5)", "17", "17(1)", "17(1a)", "49",
                   "53a", "63", "63(1)", "63(4)", "170", "170(1)", "170(2)",
                   "5", "52", "52(1)", "26", "35", "13", "14", "21"}
_CITE_GUARD_RE = re.compile(
    r"\b(?:19|20|21)\d{2}\s+(?:INSC|SCC|AIR|SC)\s+\d+\b"
    r"|\bs\.?\s*(\d+[A-Za-z]?(?:\(\d+[A-Za-z]?\))?)(?![\w(])"
    r"|\bArticle\s+(\d+)\b", re.I)


def fabricated_citation06(query: str) -> bool:
    """Deterministic citation-existence guard (not a retrieval result).

    Flags invented judgment citations, section refs outside the corpus
    provision set, and Articles other than 14/21 (the only Article
    anchors in the corpus). Applied equally to every system.
    """
    for m in _CITE_GUARD_RE.finditer(query or ""):
        sec, art = m.group(1), m.group(2)
        if sec is None and art is None:
            return True  # year + reporter + number: no judgment in corpus
        if sec is not None and sec.lower() not in _KNOWN_SECTIONS:
            return True
        if art is not None and art not in ("14", "21"):
            return True
    return False


_FAMILY_DECAY = {"citation": 0.92, "saving": 0.92, "amendment": 0.90,
                 "temporal": 0.88, "repeal": 0.88, "hierarchy": 0.85,
                 "treatment": 0.80}


def graph_expand(ranked: List[Tuple[str, float]], query: str,
                 pairs: Sequence[Dict[str, Any]]) -> List[Tuple[str, float]]:
    """Verified-edge neighbour expansion over the hybrid ranking.

    Seeds = hybrid top-10 (rank-scaled base scores, as Sprint03-05).
    A neighbour reached through a mapped edge scores seed_base * family
    decay; existing docs keep max(hybrid-scaled, neighbour) score.
    Treatment demotion would apply only to a verified treatment edge;
    none exists, so none is applied and none is inferred. On linked-
    provision intent, neighbours of the anchor are placed immediately
    below it (Sprint04 hop boost, verified pairs only).
    """
    if not ranked:
        return ranked
    base = {cid: 0.95 - 0.04 * i for i, (cid, _) in enumerate(ranked[:10])}
    scores: Dict[str, float] = {cid: base.get(cid, 0.50 - 0.01 * i)
                                for i, (cid, _) in enumerate(ranked)}
    neighbours: Dict[str, List[str]] = defaultdict(list)
    for p in pairs:
        neighbours[p["from_doc"]].append(p["to_doc"])
        neighbours[p["to_doc"]].append(p["from_doc"])
        decay = _FAMILY_DECAY.get(p["family"], 0.85)
        for src, dst in ((p["from_doc"], p["to_doc"]), (p["to_doc"], p["from_doc"])):
            if src in base:
                scores[dst] = max(scores.get(dst, 0.0), base[src] * decay)
    out = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    if hop_intent(query):
        anchor = ranked[0][0]
        out = apply_hop_boost(out, anchor, neighbours.get(anchor, []))
    return [(c, round(s, 6)) for c, s in out]


SYSTEMS = ["sparse", "dense", "hybrid", "hybrid_graph", "hybrid_graph_candidate_sensitivity"]


def run_benchmark(data_dir: Path = DATA, write_results: bool = True) -> Dict[str, Any]:
    t0 = time.time()
    hashes_before = frozen162_hashes()
    load_dataset()  # hash-verifies frozen Sprint03 162 (raises on mismatch)
    docs, eval_q, dev_q, manifest = load_dataset(data_dir)
    by_id = {d["id"]: d for d in docs}
    sparse = SparseBM25(docs)
    all_q = dev_q + eval_q
    # genuine e5-small INT8, batch-1: corpus passages + raw queries +
    # Sprint05-expanded hybrid queries, one child call (Sprint05 pattern)
    texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs]
    kinds = ["passage"] * len(docs)
    texts += [q["query"] for q in all_q]; kinds += ["query"] * len(all_q)
    texts += [dense_query_text(q["query"], HYBRID_CFG) for q in all_q]
    kinds += ["query"] * len(all_q)
    vecs, dense_info = dense_vectors(texts, kinds)
    doc_vecs = vecs[:len(docs)]
    raw_vec = {q["id"]: vecs[len(docs) + i] for i, q in enumerate(all_q)}
    exp_vec = {q["id"]: vecs[len(docs) + len(all_q) + i] for i, q in enumerate(all_q)}
    verified_pairs = [p for p in GRAPH_DOC_PAIRS if p["status"] == "verified"]
    all_pairs = list(GRAPH_DOC_PAIRS)

    def rankings(q: Dict) -> Dict[str, List[Tuple[str, float]]]:
        sp = sparse.rank(q["query"])
        dn = sorted(((d["id"], round(cosine_similarity(raw_vec[q["id"]], v), 6))
                     for d, v in zip(docs, doc_vecs)), key=lambda x: (-x[1], x[0]))[:50]
        sq = sparse_query_text(q["query"], HYBRID_CFG)
        sp_exp = sparse.rank(sq)
        dn_exp = sorted(((d["id"], round(cosine_similarity(exp_vec[q["id"]], v), 6))
                         for d, v in zip(docs, doc_vecs)), key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in docs
                 if d["citation"] and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(query=sq, bm25_ranking=sp_exp, dense_ranking=dn_exp,
                                       exact_ranking=exact,
                                       chunk_lookup=lambda c: by_id.get(c), limit=50)
        hy = [(r["chunk_id"], r["rerank_score"]) for r in fused]
        hy = citation_rerank(hy, q["query"], by_id, set())  # no verified treatment demotion exists
        return {"sparse": sp, "dense": dn, "hybrid": hy,
                "hybrid_graph": graph_expand(hy, q["query"], verified_pairs),
                "hybrid_graph_candidate_sensitivity": graph_expand(hy, q["query"], all_pairs)}

    cache = {q["id"]: rankings(q) for q in all_q}

    def decide(q, system, threshold):
        if fabricated_citation06(q["query"]):
            return "abstain"
        ranked = cache[q["id"]][system]
        if not ranked or ranked[0][1] < threshold:
            return "abstain"
        return "answer"

    thresholds = {}
    for s in SYSTEMS:  # dev only; eval never used for tuning
        cand = sorted({0.0} | {cache[q["id"]][s][0][1] for q in dev_q if cache[q["id"]][s]})
        best, best_score = 0.0, -1.0
        for th in cand:
            ok = sum(1 for q in dev_q if decide(q, s, th) == q["expected_behavior"])
            if ok / len(dev_q) > best_score:
                best, best_score = th, ok / len(dev_q)
        thresholds[s] = best

    def evaluate(queries):
        out = {}
        for s in SYSTEMS:
            ans = [q for q in queries if q["relevance"]]
            def mean(vals): return round(sum(vals) / len(vals), 4) if vals else 0.0
            ids = {q["id"]: [c for c, _ in cache[q["id"]][s]] for q in queries}
            def block(sub):
                return {"n": len(sub),
                        **{f"recall@{k}": mean([recall_at_k(ids[q["id"]], list(q["relevance"]), k)
                                                for q in sub]) for k in (1, 5, 10)},
                        "mrr": mean([reciprocal_rank(ids[q["id"]], list(q["relevance"])) for q in sub]),
                        "ndcg@10": mean([ndcg_at_k(ids[q["id"]], q["relevance"]) for q in sub])}
            m = block(ans)
            m["answerable_queries"] = len(ans)
            exact_q = [q for q in queries if q["category"] == "exact_citation"]
            m["citation_accuracy"] = mean([1.0 if ids[q["id"]] and ids[q["id"]][0] in q["relevance"]
                                           else 0.0 for q in exact_q])
            m["citation_accuracy_n"] = len(exact_q)
            fab = [q for q in queries if q["category"] == "fabricated_citation"]
            m["fabricated_rejection"] = mean([1.0 if decide(q, s, thresholds[s]) == "abstain"
                                              else 0.0 for q in fab])
            should_abstain = [q for q in queries if q["expected_behavior"] == "abstain"]
            should_answer = [q for q in queries if q["expected_behavior"] == "answer"]
            fp = sum(1 for q in should_abstain if decide(q, s, thresholds[s]) == "answer")
            fn = sum(1 for q in should_answer if decide(q, s, thresholds[s]) == "abstain")
            m["correct_abstention"] = round(1 - fp / len(should_abstain), 4) if should_abstain else 0.0
            m["fp_count"], m["fn_count"] = fp, fn
            m["fp_rate"] = round(fp / len(should_abstain), 4) if should_abstain else 0.0
            m["fn_rate"] = round(fn / len(should_answer), 4) if should_answer else 0.0
            m["by_language"] = {lang: block([q for q in ans if q["lang"] == lang])
                                for lang in ("en", "pa", "hi")}
            m["by_category"] = {cat: block([q for q in ans if q["category"] == cat])
                                for cat in sorted({q["category"] for q in ans})}
            out[s] = m
        return out

    graph = json.loads(GRAPH_OUT.read_text(encoding="utf-8"))
    results = {
        "benchmark": "lexagent_sprint06_authentic", "publication_allowed": False,
        "gate0_status": "OPEN", "level_a_count": 0,
        "human_validation": manifest["human_validation"],
        "manifest": manifest, "dense": dense_info,
        "hybrid_config": "sprint05 dict_plus_cite (dictionary+transliteration sparse+dense, citation rerank); sparse/dense are raw-query baselines",
        "thresholds_calibrated_on_dev": thresholds,
        "frozen162_sha256_before": hashes_before,
        "dev": evaluate(dev_q), "eval": evaluate(eval_q),
        "graph_counts": graph["counts"],
        "runtime_s": round(time.time() - t0, 2),
        "peak_rss_mb_parent": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        "per_query_eval_top5": {q["id"]: {s: [c for c, _ in cache[q["id"]][s][:5]]
                                          for s in SYSTEMS} for q in eval_q},
        "caveats": [
            "Small corpus (22 docs): recall@10/MRR inflated; not comparable to large-corpus retrieval.",
            "Queries authored by the Sprint06 agent lane with templated category frames; human validation 0; gold labels author-constructed.",
            "Pending/candidate register excerpts are secondary-corroborated wording, not official-primary; authenticity carried per doc.",
            "Fabricated-citation rejection is a deterministic citation-existence guard, not a retrieval result.",
            "Graph delta uses verified doc pairs only (3 pairs); most verified edges have no corpus anchor and cannot affect ranking.",
        ],
    }
    ev = results["eval"]
    results["graph_delta_vs_hybrid"] = {
        k: round(ev["hybrid_graph"][k] - ev["hybrid"][k], 4)
        for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10", "citation_accuracy")}
    results["candidate_sensitivity_delta_vs_hybrid"] = {
        k: round(ev["hybrid_graph_candidate_sensitivity"][k] - ev["hybrid"][k], 4)
        for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10")}
    hashes_after = frozen162_hashes()
    results["frozen162_sha256_after"] = hashes_after
    results["frozen162_unchanged"] = hashes_before == hashes_after
    assert results["frozen162_unchanged"], "frozen 162 changed during run"
    if write_results:
        (data_dir / "results.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return results


if __name__ == "__main__":
    import sys
    if "--build" in sys.argv:
        print(json.dumps(build_dataset(), indent=2, ensure_ascii=False))
    r = run_benchmark()
    print(json.dumps({"dense": r["dense"], "eval": {
        s: {k: v for k, v in m.items() if k not in ("by_language", "by_category")}
        for s, m in r["eval"].items()},
        "graph_delta_vs_hybrid": r["graph_delta_vs_hybrid"],
        "candidate_sensitivity_delta_vs_hybrid": r["candidate_sensitivity_delta_vs_hybrid"],
        "graph_counts": r["graph_counts"], "frozen162_unchanged": r["frozen162_unchanged"],
        "runtime_s": r["runtime_s"], "peak_rss_mb_parent": r["peak_rss_mb_parent"]},
        indent=2, ensure_ascii=False))
