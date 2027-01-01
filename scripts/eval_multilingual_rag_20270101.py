"""Real ₹0.00 cross-lingual legal RAG benchmark (PA->EN & HI->EN, 30 queries).

Measures Recall@1 (Top-1), Recall@5, Recall@10, and MRR across:
1. local_subword_dense_v1 (raw)
2. local_subword_dense_v1 + bilingual legal terminology expansion
3. paraphrase-multilingual-MiniLM-L12-v2 (raw ONNX)
4. paraphrase-multilingual-MiniLM-L12-v2 + bilingual terminology expansion
5. intfloat/multilingual-e5-large (ONNX, with proper 'query:' / 'passage:' prefixes) + raw & expanded
6. Qwen/Qwen3-Embedding-0.6B-Q (ONNX, quantized multilingual) + raw & expanded
"""

from __future__ import annotations

import json
import math
import operator
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from lexagent.legal_embeddings import SubwordDenseEmbedder
from lexagent.legal_terminology import expand_multilingual_query

# 15 core English statutory/rules passages drawn from the official Indian legal corpus.
PASSAGES: List[Tuple[str, str]] = [
    ("cpc_o7r11", "Code of Civil Procedure 1908 Order VII Rule 11 Rejection of plaint. The plaint shall be rejected where it does not disclose a cause of action, where relief claimed is undervalued and plaintiff fails to correct valuation, where plaint is insufficiently stamped and plaintiff fails to supply requisite stamp-paper within time fixed by the Court, or where suit is barred by law. Provided that time fixed shall not be extended unless exceptional cause and grave injustice."),
    ("cpc_s11", "Code of Civil Procedure 1908 Section 11 Res judicata. No Court shall try any suit or issue in which the matter directly and substantially in issue has been directly and substantially in issue in a former suit between the same parties in a Court competent to try such subsequent suit and has been heard and finally decided."),
    ("cpc_s10", "Code of Civil Procedure 1908 Section 10 Stay of suit. No Court shall proceed with the trial of any suit in which the matter in issue is also directly and substantially in issue in a previously instituted suit between the same parties."),
    ("lim_s5", "Limitation Act 1963 Section 5 Extension of prescribed period in certain cases. Any appeal or any application, other than an application under Order XXI CPC, may be admitted after the prescribed period if the appellant or applicant satisfies the court that he had sufficient cause for not preferring the appeal or making the application within such period."),
    ("bns_s103", "Bharatiya Nyaya Sanhita 2023 Section 103 Punishment for murder. Whoever commits murder shall be punished with death or imprisonment for life, and shall also be liable to fine."),
    ("bnss_s482", "Bharatiya Nagarik Suraksha Sanhita 2023 Section 482 Direction for grant of bail to person apprehending arrest (anticipatory bail). High Court or Court of Session may direct that in the event of arrest he shall be released on bail."),
    ("bnss_s173", "Bharatiya Nagarik Suraksha Sanhita 2023 Section 173 Information in cognizable cases (FIR). First Information Report may be given orally or by electronic communication and signed within three days by the person giving it."),
    ("bnss_s187", "Bharatiya Nagarik Suraksha Sanhita 2023 Section 187 Procedure when investigation cannot be completed in twenty-four hours (default bail, 60 days or 90 days detention limit)."),
    ("bsa_s63", "Bharatiya Sakshya Adhiniyam 2023 Section 63 Admissibility of electronic records. Electronic record printed or stored in optical or magnetic media is admissible in evidence without further proof if accompanied by a certificate identifying the electronic record and describing the manner of production."),
    ("cc_s12a", "Commercial Courts Act 2015 Section 12A Pre-Institution Mediation and Settlement. A suit which does not contemplate any urgent interim relief under this Act shall not be instituted unless the plaintiff exhausts the remedy of pre-institution mediation."),
    ("contract_s73", "Indian Contract Act 1872 Section 73 Compensation for loss or damage caused by breach of contract. Party who suffers by breach is entitled to receive compensation for loss naturally arising in the usual course of things. Such compensation is not to be given for any remote and indirect loss."),
    ("sra_s12", "Specific Relief Act 1963 Section 12 Specific performance of part of contract. Except as otherwise hereinafter provided in this section the court shall not direct the specific performance of a part of a contract."),
    ("sra_s41", "Specific Relief Act 1963 Section 41 Injunction when refused. An injunction cannot be granted to restrain any person from prosecuting a judicial proceeding pending at the institution of the suit, or to prevent the breach of a contract the performance of which would not be specifically enforced."),
    ("plr_s115", "Punjab Land Revenue Act 1887 Section 115 Absolute disallowance of partition and partition proceedings of revenue land holdings before Revenue Officers."),
    ("phhc_hours", "Punjab and Haryana High Court Rules and Orders Part A Court hours and Petition box. All Civil Courts in Punjab and Haryana ordinary Court hours are from 09.30 A.M. to 04.00 P.M. with luncheon interval 1 to 1.30. Petition box opened three times a day in presence of the Judge."),
    ("phhc_vc", "Punjab and Haryana High Court Model Rules on Video Conferencing Nyaya Shruti 2026 referencing Section 530 BNSS for electronic mode trials, inquiries, examination of witnesses and appellate proceedings."),
    ("phhc_copy", "Punjab and Haryana High Court Rules and Orders Vol IV Chapter 17 Copying Agency Rules for supply of certified copies of judicial records and court fee stamps verification."),
    ("pb_stamp", "The Punjab Stamp Rules 1934 interpretation of impressed stamp and adhesive court-fee stamp used under the Indian Stamp Act 1899 and Court-fees Act 1870."),
    ("cpc_s20", "Code of Civil Procedure 1908 Section 20 Other suits to be instituted where defendants reside or cause of action arises wholly or in part."),
    ("contract_s27", "Indian Contract Act 1872 Section 27 Agreement in restraint of trade void. Every agreement by which any one is restrained from exercising a lawful profession, trade or business of any kind, is to that extent void, except sale of goodwill."),
]

# 30 manually reviewed cross-lingual legal queries (15 PA->EN + 15 HI->EN).
QUERIES: List[Tuple[str, str, str]] = [
    # 15 Punjabi Gurmukhi -> English
    ("pa", "ਅਰਜ਼ੀ-ਦਾਵਾ ਖਾਰਜ ਕਰਨਾ ਘੱਟ ਕੀਮਤ ਅਤੇ ਸਟੈਂਪ ਪੇਪਰ", "cpc_o7r11"),
    ("pa", "ਪਹਿਲਾਂ ਦੇ ਮੁਕੱਦਮੇ ਕਾਰਨ ਨਵਾਂ ਦਾਵਾ ਰੋਕਣਾ ਰੇਸ ਜੂਡੀਕਾਟਾ", "cpc_s11"),
    ("pa", "ਪਹਿਲਾਂ ਤੋਂ ਚੱਲ ਰਹੇ ਮੁਕੱਦਮੇ ਉੱਤੇ ਸਟੇਅ ਲਾਉਣਾ", "cpc_s10"),
    ("pa", "ਅਪੀਲ ਦਾਖਲ ਕਰਨ ਲਈ ਸਮਾਂ ਵਧਾਉਣ ਵਾਸਤੇ ਯੋਗ ਕਾਰਨ", "lim_s5"),
    ("pa", "ਕਤਲ ਦੀ ਸਜ਼ਾ ਮੌਤ ਜਾਂ ਉਮਰ ਕੈਦ ਜੁਰਮਾਨਾ", "bns_s103"),
    ("pa", "ਗ੍ਰਿਫਤਾਰੀ ਤੋਂ ਪਹਿਲਾਂ ਅਗਾਊਂ ਜ਼ਮਾਨਤ ਹਾਈ ਕੋਰਟ ਜਾਂ ਸੈਸ਼ਨ ਕੋਰਟ", "bnss_s482"),
    ("pa", "ਇਲੈਕਟ੍ਰਾਨਿਕ ਐਫਆਈਆਰ ਤਿੰਨ ਦਿਨ ਵਿੱਚ ਸਾਈਨ ਕਰਨੀ", "bnss_s173"),
    ("pa", "ਚੌਬੀ ਘੰਟੇ ਵਿੱਚ ਜਾਂਚ ਪੂਰੀ ਨਾ ਹੋਣ ਉੱਤੇ ਡਿਫਾਲਟ ਜ਼ਮਾਨਤ", "bnss_s187"),
    ("pa", "ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਅਤੇ ਸਬੂਤ ਦੀ ਮਨਜ਼ੂਰੀ ਸਰਟੀਫਿਕੇਟ", "bsa_s63"),
    ("pa", "ਵਪਾਰਕ ਮੁਕੱਦਮੇ ਤੋਂ ਪਹਿਲਾਂ ਵਿਚੋਲਗੀ ਦੀ ਲੋੜ", "cc_s12a"),
    ("pa", "ਇਕਰਾਰਨਾਮਾ ਤੋੜਨ ਉੱਤੇ ਮੁਆਵਜ਼ਾ ਅਤੇ ਨੁਕਸਾਨ", "contract_s73"),
    ("pa", "ਇਕਰਾਰਨਾਮੇ ਦੇ ਹਿੱਸੇ ਦੀ ਖਾਸ ਪਾਲਣਾ ਦਾ ਹੁਕਮ", "sra_s12"),
    ("pa", "ਕਿਸ ਹਾਲਤ ਵਿੱਚ ਅਦਾਲਤ ਰੋਕ ਹੁਕਮ ਇਨਜੰਕਸ਼ਨ ਦੇਣ ਤੋਂ ਇਨਕਾਰ ਕਰੇਗੀ", "sra_s41"),
    ("pa", "ਮਾਲ ਮਹਿਕਮਾ ਜ਼ਮੀਨ ਦੀ ਤਕਸੀਮ ਵੰਡ ਬਾਰੇ ਅਧਿਕਾਰ", "plr_s115"),
    ("pa", "ਪੰਜਾਬ ਅਦਾਲਤੀ ਸਮਾਂ ਅਤੇ ਪਟੀਸ਼ਨ ਬਾਕਸ ਖੋਲ੍ਹਣ ਦਾ ਤਰੀਕਾ", "phhc_hours"),
    # 15 Hindi Devanagari -> English
    ("hi", "वादपत्र अस्वीकृति कम मूल्यांकन और स्टाम्प पेपर", "cpc_o7r11"),
    ("hi", "पूर्व मुकदमे के निर्णय के कारण नया वाद रोकना", "cpc_s11"),
    ("hi", "पहले से लंबित मुकदमे के कारण वाद पर स्थगन", "cpc_s10"),
    ("hi", "पर्याप्त कारण होने पर अपील की समय सीमा बढ़ाना", "lim_s5"),
    ("hi", "हत्या के लिए मृत्युदंड या आजीवन कारावास की सजा", "bns_s103"),
    ("hi", "गिरफ्तारी की आशंका पर अग्रिम जमानत का आदेश", "bnss_s482"),
    ("hi", "इलेक्ट्रॉनिक माध्यम से प्रथम सूचना रिपोर्ट तीन दिन में हस्ताक्षर", "bnss_s173"),
    ("hi", "चौबीस घंटे में जांच पूरी न होने पर डिफॉल्ट जमानत", "bnss_s187"),
    ("hi", "इलेक्ट्रॉनिक साक्ष्य की स्वीकार्यता और प्रमाण पत्र", "bsa_s63"),
    ("hi", "व्यापारिक मुकदमे से पहले मध्यस्थता की आवश्यकता", "cc_s12a"),
    ("hi", "संविदा भंग होने पर उचित मुआवजा और क्षतिपूर्ति", "contract_s73"),
    ("hi", "संविदा के भाग का विशिष्ट पालन कराने का नियम", "sra_s12"),
    ("hi", "किन मामलों में व्यादेश निषेधाज्ञा देने से इनकार किया जाएगा", "sra_s41"),
    ("hi", "राजस्व भूमि के बंटवारे विभाजन पर रोक और अधिकारी", "plr_s115"),
    ("hi", "न्यायालय में वीडियो कॉन्फ्रेंसिंग द्वारा गवाही और अपील", "phhc_vc"),
]


def _norm(v: List[float]) -> List[float]:
    m = math.sqrt(sum(x * x for x in v))
    return [x / m for x in v] if m > 0 else v


def _dot(a: List[float], b: List[float]) -> float:
    return sum(map(operator.mul, a, b))


def _metrics(ranks: List[Tuple[str, int]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for split, items in (("all", ranks), ("pa", [x for x in ranks if x[0] == "pa"]), ("hi", [x for x in ranks if x[0] == "hi"])):
        n = max(1, len(items))
        out[split] = {
            "n": len(items),
            "r1": round(sum(1 for _, r in items if r <= 1) / n, 4),
            "r5": round(sum(1 for _, r in items if r <= 5) / n, 4),
            "r10": round(sum(1 for _, r in items if r <= 10) / n, 4),
            "mrr": round(sum(1.0 / r for _, r in items) / n, 4),
        }
    return out


def _eval_embedder(label: str, doc_vecs: List[List[float]], embed_q, *, expand: bool) -> Dict[str, Any]:
    ranks: List[Tuple[str, int]] = []
    for lang, q, target_id in QUERIES:
        eff = str(expand_multilingual_query(q)["expanded"]) if expand else q
        qv = _norm(list(embed_q(eff)))
        scored = sorted(((pid, _dot(qv, dv)) for (pid, _), dv in zip(PASSAGES, doc_vecs)), key=lambda x: -x[1])
        rank = next(i for i, (pid, _) in enumerate(scored, start=1) if pid == target_id)
        ranks.append((lang, rank))
    return {"config": label, "expand_terminology": expand, **_metrics(ranks)}


def main() -> None:
    results: List[Dict[str, Any]] = []
    texts = [t for _, t in PASSAGES]

    # 1. SubwordDenseEmbedder (baseline + terminology expansion)
    sub = SubwordDenseEmbedder()
    sub_docs = [_norm(sub.embed(t)) for t in texts]
    for exp in (False, True):
        r = _eval_embedder("local_subword_dense_v1", sub_docs, sub.embed, expand=exp)
        results.append(r)
        print(json.dumps(r), flush=True)

    # 2. ONNX Neural Models via fastembed
    from fastembed import TextEmbedding

    model_specs = [
        ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "", ""),
        ("intfloat/multilingual-e5-large", "passage: ", "query: "),
        ("Qwen/Qwen3-Embedding-0.6B-Q", "", "Instruct: Given a legal query in Punjabi or Hindi, retrieve the matching Indian statutory provision.\nQuery: "),
    ]
    for mname, d_pref, q_pref in model_specs:
        t0 = time.monotonic()
        try:
            print(f"LOADING {mname} ...", flush=True)
            te = TextEmbedding(model_name=mname)
            dvecs = [_norm([float(x) for x in v]) for v in te.embed([d_pref + t for t in texts])]
            load_s = round(time.monotonic() - t0, 1)
            for exp in (False, True):
                t1 = time.monotonic()
                qcache: Dict[str, List[float]] = {}
                def _eq(q: str, _te=te, _qp=q_pref, _qc=qcache) -> List[float]:
                    if q not in _qc:
                        _qc[q] = [float(x) for x in next(_te.embed([_qp + q]))]
                    return _qc[q]
                r = _eval_embedder(mname, dvecs, _eq, expand=exp)
                r["load_and_index_s"] = load_s
                r["query_eval_s"] = round(time.monotonic() - t1, 1)
                results.append(r)
                print(json.dumps(r), flush=True)
        except Exception as exc:
            err = {"config": mname, "error": str(exc)[:300]}
            results.append(err)
            print(json.dumps(err), flush=True)

    out_path = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/dc96cb34-c41d-4849-a7e3-b69dc37220af/scratch/sprint_corpus/multilingual_eval_20270101.json")
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"SAVED {out_path}", flush=True)


if __name__ == "__main__":
    main()
