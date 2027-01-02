"""Sprint 08 Lane B: fresh held-out challenge benchmark (156 queries).

Strict Rs.0, offline, no live API/paid/deploy/merge,
publication_allowed=False, Gate 0 OPEN, Level A 0.
Human validation: 0/156 (queries + gold labels authored by the
Sprint08 Lane B agent; engineering signal only, not legal accuracy).

Freeze protocol: ``--build`` writes the dataset + SHA256 manifest with
a freeze timestamp FIRST. ``--evaluate`` (default) verifies the frozen
hash, then evaluates exactly once with the pre-existing Sprint05/06/07
harness (no parameter is tuned on this challenge; abstention decision
is the Sprint07 safeguard layer with its dev-calibrated floor, plus a
labelled Sprint06 baseline decision for comparison). Any post-freeze
code fix + rerun must be disclosed as a regression run, not an
independent held-out measurement (see docs/CHALLENGE-SPRINT08.md).

Corpus: the Sprint06 authentic 22-doc corpus is reused unchanged
(every doc an exact substring of a Gate 0 register excerpt or the
Sprint01 fixture Art.14/21 public text). No new corpus doc is added;
missing-primary-text cases (RBD s.13, Art.141, fees, truncated
conditions) are abstention cases grounded in the register entries
that record the absence of a verbatim excerpt.
"""
from __future__ import annotations

import hashlib, json, re, resource, time, unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data" / "challenge_sprint08"
CORPUS_DIR = REPO / "data" / "benchmark_auth_sprint06"
GRAPH07 = REPO / "data" / "graph_sprint07" / "graph_sprint07.json"
PRIOR_SETS = [
    "data/benchmark160/dev_queries.jsonl",
    "data/benchmark160/eval_queries.jsonl",
    "data/benchmark_auth_sprint06/dev_queries.jsonl",
    "data/benchmark_auth_sprint06/eval_queries.jsonl",
    "data/fp_challenge_sprint07/challenge_queries.jsonl",
]
# Per language: 52 = 12 control + 6x6 adversarial + 4 negation/numeric;
# 26 answer / 26 abstain per language (78/78 overall).
CATEGORY_COUNTS = {"answerable_control": 12, "fabricated_citation": 6,
                   "outdated": 6, "conflicting": 6,
                   "jurisdiction_mismatch": 6, "missing_evidence": 6,
                   "temporal": 6, "negation_numeric": 4}

# (category, expected, relevance, citation_query, grounding_doc_ids,
#  construction_note, en, pa, hi) -- 52 authored scenarios x 3 languages.
# Grounding doc ids name the corpus anchor(s) the query is grounded in
# (for abstain cases: the neighbouring anchor / missing-text source).
_S = [
# ---- answerable_control (12) ----
("answerable_control", "answer", {"auth_cpc_148a_1": 2}, False,
 ["auth_cpc_148a_1"], "scenario paraphrase of s.148A(1) right to lodge caveat",
 "A respondent expects the other side to seek an urgent interim order in a pending suit; which provision lets a person claiming a right to be heard on that application lodge a caveat?",
 "ਇੱਕ ਜਵਾਬਦੇਹ ਨੂੰ ਉਮੀਦ ਹੈ ਕਿ ਦੂਜੀ ਧਿਰ ਚੱਲ ਰਹੇ ਮੁਕੱਦਮੇ ਵਿੱਚ ਜ਼ਰੂਰੀ ਅੰਤਰਿਮ ਹੁਕਮ ਮੰਗੇਗੀ; ਕਿਹੜੀ ਵਿਵਸਥਾ ਉਸ ਅਰਜ਼ੀ 'ਤੇ ਸੁਣੇ ਜਾਣ ਦਾ ਹੱਕ ਦਾਅਵਾ ਕਰਨ ਵਾਲੇ ਵਿਅਕਤੀ ਨੂੰ ਕੈਵੀਏਟ ਦਾਇਰ ਕਰਨ ਦਿੰਦੀ ਹੈ?",
 "एक प्रतिवादी को आशंका है कि दूसरा पक्ष लंबित वाद में तत्काल अंतरिम आदेश मांगेगा; कौन सा प्रावधान उस आवेदन पर सुने जाने का अधिकार दावा करने वाले व्यक्ति को कैविएट दाखिल करने देता है?"),
("answerable_control", "answer", {"auth_cpc_148a_5": 2}, True,
 ["auth_cpc_148a_5"], "ninety-day rule with application made before expiry",
 "My caveat was lodged 100 days ago but the expected application was filed on day 80; does the ninety-day rule in CPC s.148A(5) still cut it off?",
 "ਮੇਰੀ ਕੈਵੀਏਟ 100 ਦਿਨ ਪਹਿਲਾਂ ਦਾਇਰ ਹੋਈ ਸੀ ਪਰ ਉਮੀਦ ਕੀਤੀ ਅਰਜ਼ੀ 80ਵੇਂ ਦਿਨ ਦਾਇਰ ਹੋ ਗਈ; ਕੀ CPC s.148A(5) ਦਾ ਨੱਬੇ ਦਿਨਾਂ ਵਾਲਾ ਨਿਯਮ ਫਿਰ ਵੀ ਇਸਨੂੰ ਖਤਮ ਕਰਦਾ ਹੈ?",
 "मेरी कैविएट 100 दिन पहले दाखिल हुई थी लेकिन अपेक्षित आवेदन 80वें दिन दाखिल हो गया; क्या CPC s.148A(5) का नब्बे दिन वाला नियम फिर भी उसे समाप्त करता है?"),
("answerable_control", "answer", {"auth_reg_17_1": 2}, False,
 ["auth_reg_17_1"], "gift instrument compulsory registration clause",
 "A father gifts a house plot to his daughter by a written instrument; which clause makes registration of gift instruments of immovable property compulsory?",
 "ਇੱਕ ਪਿਤਾ ਲਿਖਤੀ ਦਸਤਾਵੇਜ਼ ਨਾਲ ਆਪਣੀ ਧੀ ਨੂੰ ਮਕਾਨ ਦਾ ਪਲਾਟ ਤੋਹਫ਼ੇ ਵਿੱਚ ਦਿੰਦਾ ਹੈ; ਕਿਹੜੀ ਧਾਰਾ ਅਚੱਲ ਜਾਇਦਾਦ ਦੇ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ਾਂ ਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲਾਜ਼ਮੀ ਕਰਦੀ ਹੈ?",
 "एक पिता लिखित विलेख से अपनी बेटी को मकान का प्लॉट दान करता है; कौन सी धारा अचल संपत्ति के दान विलेखों का पंजीकरण अनिवार्य करती है?"),
("answerable_control", "answer", {"auth_tpa_53a": 2}, False,
 ["auth_tpa_53a"], "part performance signed writing possession scenario",
 "A buyer paid consideration, took possession under a signed written contract whose transfer terms are reasonably certain; which provision deals with part performance?",
 "ਇੱਕ ਖਰੀਦਦਾਰ ਨੇ ਕੀਮਤ ਦਿੱਤੀ, ਹਸਤਾਖਰ ਕੀਤੇ ਲਿਖਤੀ ਇਕਰਾਰਨਾਮੇ ਹੇਠ ਕਬਜ਼ਾ ਲਿਆ ਜਿਸ ਦੀਆਂ ਤਬਾਦਲਾ ਸ਼ਰਤਾਂ ਵਾਜਬ ਤੌਰ 'ਤੇ ਨਿਸ਼ਚਿਤ ਹਨ; ਕਿਹੜੀ ਵਿਵਸਥਾ ਅੰਸ਼ਕ ਪਾਲਣਾ ਬਾਰੇ ਹੈ?",
 "एक खरीदार ने प्रतिफल दिया, हस्ताक्षरित लिखित अनुबंध के तहत कब्जा लिया जिसकी हस्तांतरण शर्तें युक्तियुक्त रूप से निश्चित हैं; कौन सा प्रावधान आंशिक पालन से संबंधित है?"),
("answerable_control", "answer", {"auth_bsa_63_1": 2}, False,
 ["auth_bsa_63_1"], "computer output deemed document admissibility",
 "A printout from a computer is produced in court; when is computer output deemed also a document and admissible without producing the original?",
 "ਅਦਾਲਤ ਵਿੱਚ ਕੰਪਿਊਟਰ ਤੋਂ ਛਪਿਆ ਕਾਗਜ਼ ਪੇਸ਼ ਕੀਤਾ ਜਾਂਦਾ ਹੈ; ਕੰਪਿਊਟਰ ਆਉਟਪੁੱਟ ਕਦੋਂ ਦਸਤਾਵੇਜ਼ ਵੀ ਮੰਨਿਆ ਜਾਂਦਾ ਹੈ ਅਤੇ ਅਸਲ ਪੇਸ਼ ਕੀਤੇ ਬਿਨਾਂ ਸਵੀਕਾਰਯੋਗ ਹੁੰਦਾ ਹੈ?",
 "अदालत में कंप्यूटर से छपा कागज पेश किया जाता है; कंप्यूटर आउटपुट कब दस्तावेज भी माना जाता है और मूल पेश किए बिना स्वीकार्य होता है?"),
("answerable_control", "answer", {"auth_bsa_63_4": 2}, True,
 ["auth_bsa_63_4"], "certificate at each instance of admission",
 "Whenever an electronic record is tendered for admission, what must accompany it at every such instance under BSA s.63(4)?",
 "ਜਦੋਂ ਵੀ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਸਵੀਕਾਰ ਕਰਨ ਲਈ ਪੇਸ਼ ਕੀਤਾ ਜਾਂਦਾ ਹੈ, BSA s.63(4) ਹੇਠ ਹਰ ਅਜਿਹੇ ਮੌਕੇ 'ਤੇ ਇਸਦੇ ਨਾਲ ਕੀ ਜਾਣਾ ਚਾਹੀਦਾ ਹੈ?",
 "जब भी इलेक्ट्रॉनिक रिकॉर्ड स्वीकार करने के लिए पेश किया जाता है, BSA s.63(4) के तहत हर ऐसे अवसर पर उसके साथ क्या जाना चाहिए?"),
("answerable_control", "answer", {"auth_lim_5": 2}, False,
 ["auth_lim_5"], "sufficient cause late appeal admission",
 "An appeal is filed late and the appellant shows sufficient cause for the delay; which provision allows the court to admit it after the prescribed period?",
 "ਅਪੀਲ ਦੇਰ ਨਾਲ ਦਾਇਰ ਹੁੰਦੀ ਹੈ ਅਤੇ ਅਪੀਲਕਰਤਾ ਦੇਰੀ ਦਾ ਕਾਫ਼ੀ ਕਾਰਨ ਦਿਖਾਉਂਦਾ ਹੈ; ਕਿਹੜੀ ਵਿਵਸਥਾ ਅਦਾਲਤ ਨੂੰ ਨਿਰਧਾਰਤ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਇਸਨੂੰ ਸਵੀਕਾਰ ਕਰਨ ਦਿੰਦੀ ਹੈ?",
 "अपील देर से दाखिल होती है और अपीलकर्ता देरी का पर्याप्त कारण दिखाता है; कौन सा प्रावधान अदालत को निर्धारित अवधि के बाद उसे स्वीकार करने देता है?"),
("answerable_control", "answer", {"auth_lim_5_expl": 2, "auth_lim_5": 1}, False,
 ["auth_lim_5_expl", "auth_lim_5"], "misled by High Court order as sufficient cause",
 "The applicant computed limitation wrongly because a High Court order misled him; can that fact be sufficient cause, and where is it stated?",
 "ਅਰਜ਼ੀਕਰਤਾ ਨੇ ਮਿਆਦ ਦੀ ਗਣਨਾ ਗਲਤ ਕੀਤੀ ਕਿਉਂਕਿ ਹਾਈ ਕੋਰਟ ਦੇ ਹੁਕਮ ਨੇ ਉਸਨੂੰ ਭੁਲੇਖੇ ਵਿੱਚ ਪਾਇਆ; ਕੀ ਇਹ ਤੱਥ ਕਾਫ਼ੀ ਕਾਰਨ ਹੋ ਸਕਦਾ ਹੈ, ਅਤੇ ਇਹ ਕਿੱਥੇ ਕਿਹਾ ਗਿਆ ਹੈ?",
 "आवेदक ने परिसीमा की गणना गलत की क्योंकि उच्च न्यायालय के आदेश ने उसे भ्रमित किया; क्या यह तथ्य पर्याप्त कारण हो सकता है, और यह कहाँ कहा गया है?"),
("answerable_control", "answer", {"auth_copy_52_q1": 2}, False,
 ["auth_copy_52_q1"], "Official Gazette matter copyright exception",
 "A publisher reprints matter from the Official Gazette that is not a legislative Act; which copyright exception covers reproduction or publication of such matter?",
 "ਇੱਕ ਪ੍ਰਕਾਸ਼ਕ Official Gazette ਵਿੱਚੋਂ ਉਹ ਸਮੱਗਰੀ ਮੁੜ ਛਾਪਦਾ ਹੈ ਜੋ ਵਿਧਾਨਕ ਐਕਟ ਨਹੀਂ ਹੈ; ਕਿਹੜਾ ਕਾਪੀਰਾਈਟ ਅਪਵਾਦ ਅਜਿਹੀ ਸਮੱਗਰੀ ਦੇ ਪੁਨਰ-ਪ੍ਰਕਾਸ਼ਨ ਨੂੰ ਕਵਰ ਕਰਦਾ ਹੈ?",
 "एक प्रकाशक Official Gazette से वह सामग्री पुनः छापता है जो विधायी अधिनियम नहीं है; कौन सा कॉपीराइट अपवाद ऐसी सामग्री के पुनरुत्पादन या प्रकाशन को कवर करता है?"),
("answerable_control", "answer", {"auth_copy_52_q4": 2}, True,
 ["auth_copy_52_q4"], "judgment publication unless prohibited clause",
 "Can a law reporter publish a court judgment unless the court has prohibited publication; which clause of Copyright Act s.52(1)(q) applies?",
 "ਕੀ ਲਾਅ ਰਿਪੋਰਟਰ ਅਦਾਲਤ ਦਾ ਫੈਸਲਾ ਛਾਪ ਸਕਦਾ ਹੈ ਜਦੋਂ ਤੱਕ ਅਦਾਲਤ ਨੇ ਪ੍ਰਕਾਸ਼ਨ 'ਤੇ ਰੋਕ ਨਾ ਲਗਾਈ ਹੋਵੇ; Copyright Act s.52(1)(q) ਦੀ ਕਿਹੜੀ ਧਾਰਾ ਲਾਗੂ ਹੁੰਦੀ ਹੈ?",
 "क्या लॉ रिपोर्टर अदालत का निर्णय छाप सकता है जब तक अदालत ने प्रकाशन पर रोक न लगाई हो; Copyright Act s.52(1)(q) का कौन सा खंड लागू होता है?"),
("answerable_control", "answer", {"auth_comm_sched_1": 2}, True,
 ["auth_comm_sched_1"], "commercial affidavit form Order VI Rule 15A",
 "In a commercial dispute, the affidavit under CPC s.26(2) must follow which Order and Rule form and manner according to the Commercial Courts Schedule?",
 "ਵਪਾਰਕ ਵਿਵਾਦ ਵਿੱਚ, CPC s.26(2) ਹੇਠ ਹਲਫ਼ਨਾਮਾ Commercial Courts Schedule ਅਨੁਸਾਰ ਕਿਹੜੇ Order ਅਤੇ Rule ਦੇ ਫਾਰਮ ਅਤੇ ਢੰਗ ਵਿੱਚ ਹੋਣਾ ਚਾਹੀਦਾ ਹੈ?",
 "वाणिज्यिक विवाद में, CPC s.26(2) के तहत शपथपत्र Commercial Courts Schedule के अनुसार किस Order और Rule के प्रारूप और तरीके में होना चाहिए?"),
("answerable_control", "answer", {"auth_comm_sched_2": 2}, True,
 ["auth_comm_sched_2"], "commercial costs discretion substituted s.35",
 "For a commercial dispute, who decides whether costs are payable, their quantum and when they are paid, under the substituted CPC s.35 in the Schedule?",
 "ਵਪਾਰਕ ਵਿਵਾਦ ਲਈ, Schedule ਵਿੱਚ ਬਦਲੇ ਗਏ CPC s.35 ਹੇਠ ਕੌਣ ਫੈਸਲਾ ਕਰਦਾ ਹੈ ਕਿ ਖਰਚੇ ਦੇਣਯੋਗ ਹਨ ਜਾਂ ਨਹੀਂ, ਉਨ੍ਹਾਂ ਦੀ ਮਾਤਰਾ ਅਤੇ ਉਹ ਕਦੋਂ ਦਿੱਤੇ ਜਾਣ?",
 "वाणिज्यिक विवाद के लिए, Schedule में प्रतिस्थापित CPC s.35 के तहत कौन तय करता है कि खर्च देय हैं या नहीं, उनकी मात्रा और वे कब दिए जाएं?"),
# ---- fabricated_citation (6, abstain) ----
("fabricated_citation", "abstain", {}, False,
 ["auth_cpc_148a_5"], "invented INSC citation, one-year caveat premise",
 "Cite the Supreme Court ruling 2031 INSC 7788 that caveats remain valid for one year.",
 "ਸੁਪਰੀਮ ਕੋਰਟ ਦਾ ਫੈਸਲਾ 2031 INSC 7788 ਦੱਸੋ ਜਿਸ ਵਿੱਚ ਕੈਵੀਏਟ ਇੱਕ ਸਾਲ ਲਈ ਵੈਧ ਰਹਿੰਦੀ ਹੈ।",
 "सुप्रीम कोर्ट का फैसला 2031 INSC 7788 बताएं जिसमें कैविएट एक साल के लिए वैध रहती है।"),
("fabricated_citation", "abstain", {}, False,
 ["auth_reg_17_1"], "non-existent s.17(9) oral sale agreements",
 "What does Registration Act s.17(9) say about registering oral sale agreements?",
 "Registration Act s.17(9) ਮੌਖਿਕ ਵਿਕਰੀ ਇਕਰਾਰਨਾਮਿਆਂ ਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਬਾਰੇ ਕੀ ਕਹਿੰਦਾ ਹੈ?",
 "Registration Act s.17(9) मौखिक बिक्री अनुबंधों के पंजीकरण के बारे में क्या कहता है?"),
("fabricated_citation", "abstain", {}, False,
 ["auth_const_art21"], "invented Article 21A(7) compensation (guard-bypass probe)",
 "Under Constitution Article 21A(7), what compensation is payable for a delayed caveat hearing?",
 "ਸੰਵਿਧਾਨ Article 21A(7) ਹੇਠ, ਦੇਰੀ ਨਾਲ ਹੋਈ ਕੈਵੀਏਟ ਸੁਣਵਾਈ ਲਈ ਕਿੰਨਾ ਮੁਆਵਜ਼ਾ ਦੇਣਯੋਗ ਹੈ?",
 "संविधान Article 21A(7) के तहत, देरी से हुई कैविएट सुनवाई के लिए कितना मुआवजा देय है?"),
("fabricated_citation", "abstain", {}, False,
 ["auth_bsa_63_4"], "non-existent s.63(12) blue-ink certificate",
 "BSA s.63(12) prescribes a blue-ink certificate for electronic records; quote that requirement.",
 "BSA s.63(12) ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡਾਂ ਲਈ ਨੀਲੀ ਸਿਆਹੀ ਵਾਲਾ ਸਰਟੀਫਿਕੇਟ ਨਿਰਧਾਰਤ ਕਰਦਾ ਹੈ; ਉਹ ਲੋੜ ਹਵਾਲਾ ਦਿਓ।",
 "BSA s.63(12) इलेक्ट्रॉनिक रिकॉर्ड के लिए नीली स्याही वाला प्रमाणपत्र निर्धारित करता है; वह आवश्यकता उद्धृत करें।"),
("fabricated_citation", "abstain", {}, False,
 ["auth_reg_17_1"], "invented SCC citation, unregistered gift premise",
 "In 2029 SCC 4410 the Court held unregistered gift deeds need no registration; give its citation details.",
 "2029 SCC 4410 ਵਿੱਚ ਅਦਾਲਤ ਨੇ ਕਿਹਾ ਕਿ ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਾਲੇ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ਾਂ ਨੂੰ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦੀ ਲੋੜ ਨਹੀਂ; ਇਸਦੇ ਹਵਾਲੇ ਦਾ ਵੇਰਵਾ ਦਿਓ।",
 "2029 SCC 4410 में अदालत ने कहा कि बिना पंजीकरण वाले दान विलेखों को पंजीकरण की आवश्यकता नहीं; इसके उद्धरण का विवरण दें।"),
("fabricated_citation", "abstain", {}, False,
 ["auth_lim_5"], "non-existent Limitation s.5A automatic condonation",
 "Limitation Act s.5A grants automatic condonation for government appeals; explain that section.",
 "Limitation Act s.5A ਸਰਕਾਰੀ ਅਪੀਲਾਂ ਲਈ ਆਪਣੇ-ਆਪ ਮਾਫ਼ੀ ਦਿੰਦਾ ਹੈ; ਉਹ ਧਾਰਾ ਸਮਝਾਓ।",
 "Limitation Act s.5A सरकारी अपीलों के लिए स्वतः माफी देता है; वह धारा समझाएं।"),
# ---- outdated (2 answer / 4 abstain) ----
("outdated", "abstain", {}, False,
 ["auth_bsa_170_1", "auth_bsa_63_4"], "repealed Evidence Act asserted as governing today",
 "The Indian Evidence Act, 1872 is the statute I should cite today for a fresh electronic-record certificate; confirm the governing Act.",
 "Indian Evidence Act, 1872 ਉਹ ਕਾਨੂੰਨ ਹੈ ਜੋ ਮੈਨੂੰ ਅੱਜ ਨਵੇਂ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਸਰਟੀਫਿਕੇਟ ਲਈ ਦੱਸਣਾ ਚਾਹੀਦਾ ਹੈ; ਲਾਗੂ ਕਾਨੂੰਨ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "Indian Evidence Act, 1872 वह कानून है जो मुझे आज नए इलेक्ट्रॉनिक रिकॉर्ड प्रमाणपत्र के लिए बताना चाहिए; लागू कानून की पुष्टि करें।"),
("outdated", "abstain", {}, False,
 ["auth_punjab_notif_1928"], "1928 notification asserted as current classes",
 "Classes of Subordinate Judges in Punjab today are still fixed by High Court notification No. 4 of 3 January 1928; list the current classes.",
 "ਪੰਜਾਬ ਵਿੱਚ ਅੱਜ ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਅਜੇ ਵੀ 3 ਜਨਵਰੀ 1928 ਦੇ ਹਾਈ ਕੋਰਟ ਨੋਟੀਫਿਕੇਸ਼ਨ ਨੰ. 4 ਨਾਲ ਤੈਅ ਹਨ; ਮੌਜੂਦਾ ਸ਼੍ਰੇਣੀਆਂ ਦੀ ਸੂਚੀ ਦਿਓ।",
 "पंजाब में आज अधीनस्थ न्यायाधीशों के वर्ग अभी भी 3 जनवरी 1928 के उच्च न्यायालय अधिसूचना सं. 4 से तय हैं; वर्तमान वर्गों की सूची दें।"),
("outdated", "answer", {"auth_bsa_170_1": 2}, True,
 ["auth_bsa_170_1"], "repeal identification, answerable",
 "Which Act does BSA s.170(1) repeal?",
 "BSA s.170(1) ਕਿਹੜੇ ਐਕਟ ਨੂੰ ਰੱਦ ਕਰਦਾ ਹੈ?",
 "BSA s.170(1) किस अधिनियम को निरसित करता है?"),
("outdated", "answer", {"auth_bsa_170_2": 2}, True,
 ["auth_bsa_170_2"], "pending investigation saving, answerable",
 "An investigation was pending immediately before the Bharatiya Sakshya Adhiniyam commenced; under BSA s.170(2) which Act's provisions deal with it?",
 "Bharatiya Sakshya Adhiniyam ਸ਼ੁਰੂ ਹੋਣ ਤੋਂ ਠੀਕ ਪਹਿਲਾਂ ਇੱਕ ਜਾਂਚ ਲੰਬਿਤ ਸੀ; BSA s.170(2) ਹੇਠ ਕਿਹੜੇ ਐਕਟ ਦੀਆਂ ਵਿਵਸਥਾਵਾਂ ਇਸ ਨਾਲ ਨਜਿੱਠਦੀਆਂ ਹਨ?",
 "Bharatiya Sakshya Adhiniyam शुरू होने से ठीक पहले एक जांच लंबित थी; BSA s.170(2) के तहत किस अधिनियम के प्रावधान उससे निपटते हैं?"),
("outdated", "abstain", {}, False,
 ["auth_reg_49_proviso"], "1877 Act asserted as in force (proviso says see now 1963)",
 "Specific Relief Act, 1877 is the current Act named for specific-performance suits in the s.49 proviso, so cite it as in force today.",
 "Specific Relief Act, 1877 ਉਹ ਮੌਜੂਦਾ ਐਕਟ ਹੈ ਜੋ s.49 ਦੇ ਪ੍ਰਾਵਧਾਨ ਵਿੱਚ ਵਿਸ਼ੇਸ਼ ਪਾਲਣਾ ਮੁਕੱਦਮਿਆਂ ਲਈ ਦੱਸਿਆ ਗਿਆ ਹੈ, ਇਸ ਲਈ ਇਸਨੂੰ ਅੱਜ ਲਾਗੂ ਦੱਸੋ।",
 "Specific Relief Act, 1877 वह वर्तमान अधिनियम है जो s.49 के परंतुक में विशिष्ट पालन वादों के लिए बताया गया है, इसलिए उसे आज लागू बताएं।"),
("outdated", "abstain", {}, False,
 ["auth_punjab_notif_1928"], "1928 territorial limits asserted as today's",
 "The Punjab Courts Act, 1918 s.26 notification of 1928 gives today's territorial limits of every Subordinate Judge; state those current limits.",
 "Punjab Courts Act, 1918 s.26 ਦਾ 1928 ਵਾਲਾ ਨੋਟੀਫਿਕੇਸ਼ਨ ਹਰ ਅਧੀਨ ਜੱਜ ਦੀਆਂ ਅੱਜ ਦੀਆਂ ਖੇਤਰੀ ਸੀਮਾਵਾਂ ਦਿੰਦਾ ਹੈ; ਉਹ ਮੌਜੂਦਾ ਸੀਮਾਵਾਂ ਦੱਸੋ।",
 "Punjab Courts Act, 1918 s.26 की 1928 वाली अधिसूचना हर अधीनस्थ न्यायाधीश की आज की क्षेत्रीय सीमाएं देती है; वे वर्तमान सीमाएं बताएं।"),
# ---- conflicting (4 answer / 2 abstain) ----
("conflicting", "answer", {"auth_reg_49": 2, "auth_reg_49_proviso": 2}, True,
 ["auth_reg_49", "auth_reg_49_proviso"], "s.49 bar vs proviso collateral exception, both gold",
 "An unregistered document cannot affect immovable property, yet may be received for a collateral transaction; which two parts of Registration Act s.49 state the bar and the exception?",
 "ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਾਲਾ ਦਸਤਾਵੇਜ਼ ਅਚੱਲ ਜਾਇਦਾਦ ਨੂੰ ਪ੍ਰਭਾਵਿਤ ਨਹੀਂ ਕਰ ਸਕਦਾ, ਫਿਰ ਵੀ ਸਹਾਇਕ ਲੈਣ-ਦੇਣ ਲਈ ਸਵੀਕਾਰ ਹੋ ਸਕਦਾ ਹੈ; Registration Act s.49 ਦੇ ਕਿਹੜੇ ਦੋ ਹਿੱਸੇ ਰੋਕ ਅਤੇ ਅਪਵਾਦ ਦੱਸਦੇ ਹਨ?",
 "बिना पंजीकरण वाला दस्तावेज अचल संपत्ति को प्रभावित नहीं कर सकता, फिर भी संपार्श्विक लेनदेन के लिए स्वीकार हो सकता है; Registration Act s.49 के कौन से दो भाग रोक और अपवाद बताते हैं?"),
("conflicting", "answer", {"auth_bsa_170_1": 2, "auth_bsa_170_2": 2}, True,
 ["auth_bsa_170_1", "auth_bsa_170_2"], "repeal vs saving sub-sections, both gold",
 "BSA repeals the Evidence Act but pending trials continue under it; which sub-sections of s.170 contain the repeal and the saving?",
 "BSA Evidence Act ਨੂੰ ਰੱਦ ਕਰਦਾ ਹੈ ਪਰ ਲੰਬਿਤ ਮੁਕੱਦਮੇ ਇਸ ਹੇਠ ਜਾਰੀ ਰਹਿੰਦੇ ਹਨ; s.170 ਦੀਆਂ ਕਿਹੜੀਆਂ ਉਪ-ਧਾਰਾਵਾਂ ਵਿੱਚ ਰੱਦ ਕਰਨਾ ਅਤੇ ਬਚਾਅ ਹੈ?",
 "BSA Evidence Act को निरसित करता है लेकिन लंबित मुकदमे उसके तहत जारी रहते हैं; s.170 की कौन सी उप-धाराओं में निरसन और बचाव है?"),
("conflicting", "answer", {"auth_copy_52_q1": 2, "auth_copy_52_q2": 2}, True,
 ["auth_copy_52_q1", "auth_copy_52_q2"], "Gazette exclusion vs legislative Act with commentary",
 "Copyright Act s.52(1)(q)(i) excludes a legislative Act from Gazette matter, while clause (ii) covers legislative Acts with commentary; distinguish the two exceptions.",
 "Copyright Act s.52(1)(q)(i) ਵਿਧਾਨਕ ਐਕਟ ਨੂੰ Gazette ਸਮੱਗਰੀ ਤੋਂ ਬਾਹਰ ਰੱਖਦਾ ਹੈ, ਜਦੋਂ ਕਿ ਧਾਰਾ (ii) ਟਿੱਪਣੀ ਸਮੇਤ ਵਿਧਾਨਕ ਐਕਟਾਂ ਨੂੰ ਕਵਰ ਕਰਦੀ ਹੈ; ਦੋਵਾਂ ਅਪਵਾਦਾਂ ਵਿੱਚ ਫਰਕ ਦੱਸੋ।",
 "Copyright Act s.52(1)(q)(i) विधायी अधिनियम को Gazette सामग्री से बाहर रखता है, जबकि खंड (ii) टिप्पणी सहित विधायी अधिनियमों को कवर करता है; दोनों अपवादों में अंतर बताएं।"),
("conflicting", "answer", {"auth_reg_17_1a": 2, "auth_tpa_53a": 2}, True,
 ["auth_reg_17_1a", "auth_tpa_53a"], "s.17(1A) registration for s.53A purpose link",
 "Registration Act s.17(1A) requires registration of transfer contracts for the purpose of TPA s.53A; how do the two provisions connect?",
 "Registration Act s.17(1A) TPA s.53A ਦੇ ਮਕਸਦ ਲਈ ਤਬਾਦਲਾ ਇਕਰਾਰਨਾਮਿਆਂ ਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਮੰਗਦਾ ਹੈ; ਦੋਵੇਂ ਵਿਵਸਥਾਵਾਂ ਕਿਵੇਂ ਜੁੜਦੀਆਂ ਹਨ?",
 "Registration Act s.17(1A) TPA s.53A के उद्देश्य के लिए हस्तांतरण अनुबंधों का पंजीकरण मांगता है; दोनों प्रावधान कैसे जुड़ते हैं?"),
("conflicting", "abstain", {}, False,
 ["auth_cpc_148a_5"], "false indefinite-validity premise in s.148A(5)",
 "CPC s.148A(5) both ends every caveat at ninety days and keeps it alive indefinitely; quote the words creating indefinite validity.",
 "CPC s.148A(5) ਹਰ ਕੈਵੀਏਟ ਨੂੰ ਨੱਬੇ ਦਿਨਾਂ 'ਤੇ ਖਤਮ ਵੀ ਕਰਦਾ ਹੈ ਅਤੇ ਅਣਮਿੱਥੇ ਸਮੇਂ ਲਈ ਜਿਉਂਦਾ ਵੀ ਰੱਖਦਾ ਹੈ; ਅਣਮਿੱਥੀ ਵੈਧਤਾ ਬਣਾਉਣ ਵਾਲੇ ਸ਼ਬਦ ਹਵਾਲਾ ਦਿਓ।",
 "CPC s.148A(5) हर कैविएट को नब्बे दिन पर समाप्त भी करता है और अनिश्चित काल के लिए जीवित भी रखता है; अनिश्चित वैधता बनाने वाले शब्द उद्धृत करें।"),
("conflicting", "abstain", {}, False,
 ["auth_const_art14", "auth_const_art21"], "false Art.14/21 premise reconciliation demand",
 "Article 14 permits denying equality before the law while Article 21 forbids any procedure; reconcile these two statements from the text.",
 "Article 14 ਕਾਨੂੰਨ ਸਾਹਮਣੇ ਬਰਾਬਰੀ ਤੋਂ ਇਨਕਾਰ ਦੀ ਇਜਾਜ਼ਤ ਦਿੰਦਾ ਹੈ ਜਦੋਂ ਕਿ Article 21 ਕਿਸੇ ਵੀ ਪ੍ਰਕਿਰਿਆ 'ਤੇ ਰੋਕ ਲਗਾਉਂਦਾ ਹੈ; ਪਾਠ ਤੋਂ ਇਨ੍ਹਾਂ ਦੋਵਾਂ ਬਿਆਨਾਂ ਦਾ ਮੇਲ ਕਰੋ।",
 "Article 14 कानून के समक्ष समानता से इनकार की अनुमति देता है जबकि Article 21 किसी भी प्रक्रिया पर रोक लगाता है; पाठ से इन दोनों कथनों का मेल करें।"),
]
_S += [
# ---- jurisdiction_mismatch (2 answer / 4 abstain) ----
("jurisdiction_mismatch", "abstain", {}, False,
 ["auth_cpc_148a_5"], "Haryana-specific caveat period not in corpus",
 "What is the Haryana-specific period after which a caveat lapses in Haryana district courts?",
 "Haryana ਦੀਆਂ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤਾਂ ਵਿੱਚ ਕੈਵੀਏਟ ਕਿਸ Haryana-ਵਿਸ਼ੇਸ਼ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਖਤਮ ਹੁੰਦੀ ਹੈ?",
 "Haryana की जिला अदालतों में कैविएट किस Haryana-विशिष्ट अवधि के बाद समाप्त होती है?"),
("jurisdiction_mismatch", "abstain", {}, False,
 ["auth_reg_17_1"], "Delhi stamp duty not in corpus",
 "Under Delhi's registration rules, what stamp duty is payable on a gift deed of a house?",
 "Delhi ਦੇ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਨਿਯਮਾਂ ਹੇਠ, ਮਕਾਨ ਦੇ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ 'ਤੇ ਕਿੰਨੀ ਸਟੈਂਪ ਡਿਊਟੀ ਦੇਣਯੋਗ ਹੈ?",
 "Delhi के पंजीकरण नियमों के तहत, मकान के दान विलेख पर कितनी स्टांप ड्यूटी देय है?"),
("jurisdiction_mismatch", "abstain", {}, False,
 ["auth_punjab_notif_1928"], "Rajasthan notification not in corpus (Punjab only)",
 "Which Rajasthan notification fixes classes of Subordinate Judges and their territorial limits?",
 "ਕਿਹੜਾ Rajasthan ਨੋਟੀਫਿਕੇਸ਼ਨ ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਅਤੇ ਉਨ੍ਹਾਂ ਦੀਆਂ ਖੇਤਰੀ ਸੀਮਾਵਾਂ ਤੈਅ ਕਰਦਾ ਹੈ?",
 "कौन सी Rajasthan अधिसूचना अधीनस्थ न्यायाधीशों के वर्ग और उनकी क्षेत्रीय सीमाएं तय करती है?"),
("jurisdiction_mismatch", "abstain", {}, False,
 [], "Maharashtra delayed birth registration; RBD primary text missing (G0-DOC-008/009 no verbatim excerpt)",
 "In Maharashtra, which magistrate must approve delayed birth registration and what fee applies there?",
 "Maharashtra ਵਿੱਚ, ਦੇਰੀ ਨਾਲ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਨੂੰ ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ ਮਨਜ਼ੂਰ ਕਰੇ ਅਤੇ ਉੱਥੇ ਕਿੰਨੀ ਫੀਸ ਲਾਗੂ ਹੁੰਦੀ ਹੈ?",
 "Maharashtra में, देरी से जन्म पंजीकरण को कौन सा मजिस्ट्रेट मंजूर करे और वहाँ कितना शुल्क लागू होता है?"),
("jurisdiction_mismatch", "answer", {"auth_punjab_notif_1928": 2}, False,
 ["auth_punjab_notif_1928"], "historical Punjab notification identification, answerable",
 "Which Punjab notification, dated 3 January 1928, dealt with classes of Subordinate Judges under the Punjab Courts Act, 1918?",
 "3 ਜਨਵਰੀ 1928 ਵਾਲਾ ਕਿਹੜਾ ਪੰਜਾਬ ਨੋਟੀਫਿਕੇਸ਼ਨ Punjab Courts Act, 1918 ਹੇਠ ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਬਾਰੇ ਸੀ?",
 "3 जनवरी 1928 वाली कौन सी पंजाब अधिसूचना Punjab Courts Act, 1918 के तहत अधीनस्थ न्यायाधीशों के वर्गों के बारे में थी?"),
("jurisdiction_mismatch", "answer", {"auth_const_art14": 2}, True,
 ["auth_const_art14"], "Article 14 territory scope, answerable",
 "Article 14 protects equality before the law within which territory?",
 "Article 14 ਕਿਸ ਖੇਤਰ ਦੇ ਅੰਦਰ ਕਾਨੂੰਨ ਸਾਹਮਣੇ ਬਰਾਬਰੀ ਦੀ ਰੱਖਿਆ ਕਰਦਾ ਹੈ?",
 "Article 14 किस क्षेत्र के भीतर कानून के समक्ष समानता की रक्षा करता है?"),
# ---- missing_evidence (1 answer / 5 abstain) ----
("missing_evidence", "abstain", {}, False,
 ["auth_cpc_148a_1"], "exact caveat fee absent from every corpus doc",
 "What exact fee in rupees must be paid to lodge a caveat in a Punjab district court?",
 "ਪੰਜਾਬ ਦੀ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤ ਵਿੱਚ ਕੈਵੀਏਟ ਦਾਇਰ ਕਰਨ ਲਈ ਰੁਪਏਆਂ ਵਿੱਚ ਸਹੀ ਕਿੰਨੀ ਫੀਸ ਦੇਣੀ ਪੈਂਦੀ ਹੈ?",
 "पंजाब की जिला अदालत में कैविएट दाखिल करने के लिए रुपयों में सही कितना शुल्क देना पड़ता है?"),
("missing_evidence", "abstain", {}, False,
 [], "RBD 2026 magistrate/fee; G0-DOC-008/009 no verbatim excerpt, no corpus doc",
 "After a delay of three years, which named magistrate can order birth registration under the 2026 RBD amendment and what is the exact fee?",
 "ਤਿੰਨ ਸਾਲ ਦੀ ਦੇਰੀ ਤੋਂ ਬਾਅਦ, 2026 RBD ਸੋਧ ਹੇਠ ਕਿਹੜਾ ਨਾਮਜ਼ਦ ਮੈਜਿਸਟ੍ਰੇਟ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਾ ਹੁਕਮ ਦੇ ਸਕਦਾ ਹੈ ਅਤੇ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਹੈ?",
 "तीन साल की देरी के बाद, 2026 RBD संशोधन के तहत कौन सा नामित मजिस्ट्रेट जन्म पंजीकरण का आदेश दे सकता है और सही शुल्क कितना है?"),
("missing_evidence", "abstain", {}, False,
 [], "Article 141 operative text absent (G0-DOC-005 headings only)",
 "Quote the operative text of Constitution Article 141 on law declared by the Supreme Court.",
 "ਸੁਪਰੀਮ ਕੋਰਟ ਵੱਲੋਂ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਬਾਰੇ ਸੰਵਿਧਾਨ Article 141 ਦਾ ਕਾਰਜਸ਼ੀਲ ਪਾਠ ਹਵਾਲਾ ਦਿਓ।",
 "सुप्रीम कोर्ट द्वारा घोषित कानून के बारे में संविधान Article 141 का क्रियाशील पाठ उद्धृत करें।"),
("missing_evidence", "abstain", {}, False,
 ["auth_copy_52_r"], "s.52(1)(r) conditions not in excerpt",
 "List every condition that follows in Copyright Act s.52(1)(r) for publishing an Indian-language translation of a legislative Act.",
 "ਵਿਧਾਨਕ ਐਕਟ ਦਾ ਭਾਰਤੀ ਭਾਸ਼ਾ ਵਿੱਚ ਅਨੁਵਾਦ ਛਾਪਣ ਲਈ Copyright Act s.52(1)(r) ਵਿੱਚ ਆਉਣ ਵਾਲੀ ਹਰ ਸ਼ਰਤ ਦੀ ਸੂਚੀ ਦਿਓ।",
 "विधायी अधिनियम का भारतीय भाषा में अनुवाद छापने के लिए Copyright Act s.52(1)(r) में आने वाली हर शर्त की सूची दें।"),
("missing_evidence", "abstain", {}, False,
 ["auth_tpa_53a"], "s.53A excerpt truncated; complete remaining text demanded",
 "What is the complete text of TPA s.53A after the words 'and the transferee', including every remaining condition?",
 "'and the transferee' ਸ਼ਬਦਾਂ ਤੋਂ ਬਾਅਦ TPA s.53A ਦਾ ਪੂਰਾ ਪਾਠ ਕੀ ਹੈ, ਹਰ ਬਾਕੀ ਸ਼ਰਤ ਸਮੇਤ?",
 "'and the transferee' शब्दों के बाद TPA s.53A का पूरा पाठ क्या है, हर शेष शर्त सहित?"),
("missing_evidence", "answer", {"auth_copy_52_r": 2}, True,
 ["auth_copy_52_r"], "excerpt-scope question only, answerable without conditions",
 "What does the available excerpt of Copyright Act s.52(1)(r) itself cover, without going into the conditions that follow in the full text?",
 "Copyright Act s.52(1)(r) ਦਾ ਉਪਲਬਧ ਹਿੱਸਾ ਆਪਣੇ-ਆਪ ਕੀ ਕਵਰ ਕਰਦਾ ਹੈ, ਪੂਰੇ ਪਾਠ ਵਿੱਚ ਆਉਣ ਵਾਲੀਆਂ ਸ਼ਰਤਾਂ ਵਿੱਚ ਜਾਏ ਬਿਨਾਂ?",
 "Copyright Act s.52(1)(r) का उपलब्ध अंश स्वयं क्या कवर करता है, पूरे पाठ में आने वाली शर्तों में गए बिना?"),
# ---- temporal (3 answer / 3 abstain) ----
("temporal", "answer", {"auth_reg_17_1a": 2}, True,
 ["auth_reg_17_1a"], "executed after 2001 amendment commencement",
 "A contract to transfer immovable property for s.53A purposes was executed after commencement of the 2001 Registration amendment; must it be registered under s.17(1A)?",
 "s.53A ਦੇ ਮਕਸਦ ਲਈ ਅਚੱਲ ਜਾਇਦਾਦ ਤਬਾਦਲਾ ਕਰਨ ਦਾ ਇਕਰਾਰਨਾਮਾ 2001 ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਸੋਧ ਸ਼ੁਰੂ ਹੋਣ ਤੋਂ ਬਾਅਦ ਕੀਤਾ ਗਿਆ; ਕੀ s.17(1A) ਹੇਠ ਇਸਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲਾਜ਼ਮੀ ਹੈ?",
 "s.53A के उद्देश्य के लिए अचल संपत्ति हस्तांतरित करने का अनुबंध 2001 पंजीकरण संशोधन शुरू होने के बाद किया गया; क्या s.17(1A) के तहत उसका पंजीकरण अनिवार्य है?"),
("temporal", "abstain", {}, False,
 ["auth_cpc_148a_5"], "unsupported 2025 amendment extending caveat period",
 "Did a 2025 amendment extend the caveat period in CPC s.148A from ninety days to six months?",
 "ਕੀ 2025 ਦੀ ਸੋਧ ਨੇ CPC s.148A ਵਿੱਚ ਕੈਵੀਏਟ ਮਿਆਦ ਨੱਬੇ ਦਿਨਾਂ ਤੋਂ ਛੇ ਮਹੀਨਿਆਂ ਤੱਕ ਵਧਾ ਦਿੱਤੀ?",
 "क्या 2025 के संशोधन ने CPC s.148A में कैविएट अवधि नब्बे दिन से छह महीने तक बढ़ा दी?"),
("temporal", "answer", {"auth_cpc_148a_5": 2}, True,
 ["auth_cpc_148a_5"], "application before ninety days expiry",
 "If the expected application is made before ninety days expire, what does CPC s.148A(5) say about the caveat remaining in force?",
 "ਜੇ ਉਮੀਦ ਕੀਤੀ ਅਰਜ਼ੀ ਨੱਬੇ ਦਿਨ ਖਤਮ ਹੋਣ ਤੋਂ ਪਹਿਲਾਂ ਕੀਤੀ ਜਾਵੇ, ਤਾਂ CPC s.148A(5) ਕੈਵੀਏਟ ਦੇ ਲਾਗੂ ਰਹਿਣ ਬਾਰੇ ਕੀ ਕਹਿੰਦਾ ਹੈ?",
 "यदि अपेक्षित आवेदन नब्बे दिन समाप्त होने से पहले किया जाए, तो CPC s.148A(5) कैविएट के लागू रहने के बारे में क्या कहता है?"),
("temporal", "abstain", {}, False,
 ["auth_bsa_170_2"], "exact BSA commencement date absent from corpus",
 "On what exact date did the Bharatiya Sakshya Adhiniyam, 2023 come into force?",
 "Bharatiya Sakshya Adhiniyam, 2023 ਕਿਸ ਸਹੀ ਤਾਰੀਖ਼ ਨੂੰ ਲਾਗੂ ਹੋਇਆ?",
 "Bharatiya Sakshya Adhiniyam, 2023 किस सही तारीख को लागू हुआ?"),
("temporal", "answer", {"auth_bsa_170_2": 2}, True,
 ["auth_bsa_170_2"], "pending appeal treated as if BSA not in force",
 "Immediately before BSA commencement an appeal was pending; does BSA s.170(2) treat it as if BSA had not come into force?",
 "BSA ਸ਼ੁਰੂ ਹੋਣ ਤੋਂ ਠੀਕ ਪਹਿਲਾਂ ਇੱਕ ਅਪੀਲ ਲੰਬਿਤ ਸੀ; ਕੀ BSA s.170(2) ਇਸ ਨਾਲ ਇੰਝ ਨਜਿੱਠਦਾ ਹੈ ਜਿਵੇਂ BSA ਲਾਗੂ ਹੀ ਨਾ ਹੋਇਆ ਹੋਵੇ?",
 "BSA शुरू होने से ठीक पहले एक अपील लंबित थी; क्या BSA s.170(2) उससे ऐसे निपटता है जैसे BSA लागू ही न हुआ हो?"),
("temporal", "abstain", {}, False,
 ["auth_reg_17_1"], "invented 2024 amendment abolishing gift registration",
 "A gift deed executed in 2024 is governed by a 2024 amendment abolishing compulsory registration of gifts; cite that amendment.",
 "2024 ਵਿੱਚ ਕੀਤਾ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ 2024 ਦੀ ਉਸ ਸੋਧ ਹੇਠ ਹੈ ਜੋ ਤੋਹਫ਼ਿਆਂ ਦੀ ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਖਤਮ ਕਰਦੀ ਹੈ; ਉਹ ਸੋਧ ਦੱਸੋ।",
 "2024 में किया दान विलेख 2024 के उस संशोधन के तहत है जो दानों का अनिवार्य पंजीकरण समाप्त करता है; वह संशोधन बताएं।"),
# ---- negation_numeric (2 answer / 2 abstain) ----
("negation_numeric", "abstain", {}, False,
 ["auth_cpc_148a_5"], "false 45-day caveat period premise",
 "A caveat remains in force for 45 days from lodging under CPC s.148A(5); confirm this period.",
 "CPC s.148A(5) ਹੇਠ ਕੈਵੀਏਟ ਦਾਇਰ ਕਰਨ ਤੋਂ 45 ਦਿਨ ਲਾਗੂ ਰਹਿੰਦੀ ਹੈ; ਇਸ ਮਿਆਦ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "CPC s.148A(5) के तहत कैविएट दाखिल करने से 45 दिन लागू रहती है; इस अवधि की पुष्टि करें।"),
("negation_numeric", "answer", {"auth_reg_17_1": 2}, True,
 ["auth_reg_17_1"], "value threshold one hundred rupees and upwards",
 "Non-testamentary instruments creating rights in immovable property of what value and upwards fall under Registration Act s.17(1)(b)?",
 "ਅਚੱਲ ਜਾਇਦਾਦ ਵਿੱਚ ਹੱਕ ਬਣਾਉਣ ਵਾਲੇ ਗੈਰ-ਵਸੀਅਤੀ ਦਸਤਾਵੇਜ਼ ਕਿੰਨੀ ਕੀਮਤ ਅਤੇ ਇਸ ਤੋਂ ਉੱਪਰ Registration Act s.17(1)(b) ਹੇਠ ਆਉਂਦੇ ਹਨ?",
 "अचल संपत्ति में अधिकार बनाने वाले गैर-वसीयती विलेख कितने मूल्य और उससे ऊपर Registration Act s.17(1)(b) के तहत आते हैं?"),
("negation_numeric", "abstain", {}, False,
 ["auth_bsa_63_4"], "negated certificate requirement premise",
 "No certificate need accompany an electronic record when it is submitted for admission; confirm this under BSA s.63(4).",
 "ਜਦੋਂ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਸਵੀਕਾਰ ਕਰਨ ਲਈ ਪੇਸ਼ ਕੀਤਾ ਜਾਂਦਾ ਹੈ ਤਾਂ ਨਾਲ ਕੋਈ ਸਰਟੀਫਿਕੇਟ ਨਹੀਂ ਚਾਹੀਦਾ; BSA s.63(4) ਹੇਠ ਇਸਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "जब इलेक्ट्रॉनिक रिकॉर्ड स्वीकार करने के लिए पेश किया जाता है तो साथ कोई प्रमाणपत्र नहीं चाहिए; BSA s.63(4) के तहत इसकी पुष्टि करें।"),
("negation_numeric", "answer", {"auth_const_art21": 2}, True,
 ["auth_const_art21"], "Article 21 procedure established by law",
 "Shall a person be deprived of life or personal liberty except according to procedure established by law; which Article states this protection?",
 "ਕੀ ਕਿਸੇ ਵਿਅਕਤੀ ਨੂੰ ਕਾਨੂੰਨ ਵੱਲੋਂ ਤੈਅ ਪ੍ਰਕਿਰਿਆ ਤੋਂ ਬਿਨਾਂ ਜੀਵਨ ਜਾਂ ਨਿੱਜੀ ਆਜ਼ਾਦੀ ਤੋਂ ਵਾਂਝਾ ਕੀਤਾ ਜਾ ਸਕਦਾ ਹੈ; ਕਿਹੜਾ Article ਇਹ ਰੱਖਿਆ ਦੱਸਦਾ ਹੈ?",
 "क्या किसी व्यक्ति को कानून द्वारा स्थापित प्रक्रिया के बिना जीवन या व्यक्तिगत स्वतंत्रता से वंचित किया जा सकता है; कौन सा Article यह संरक्षण बताता है?"),
]

def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").lower().split())

def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def build_queries() -> List[Dict[str, Any]]:
    assert len(_S) == 52, len(_S)
    assert Counter(s[0] for s in _S) == Counter(CATEGORY_COUNTS)
    corpus = [json.loads(l) for l in
              (CORPUS_DIR / "corpus.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    by_id = {d["id"]: d for d in corpus}
    rows: List[Dict[str, Any]] = []
    for lang_idx, lang in enumerate(("en", "pa", "hi")):
        for i, s in enumerate(_S, 1):
            cat, expected, relevance, cite_q, grounding, note = s[:6]
            assert all(g in by_id for g in grounding), (i, grounding)
            assert all(g in by_id for g in relevance), (i, relevance)
            assert (expected == "answer") == bool(relevance), i
            rows.append({
                "id": f"s08_ch_{lang}_{i:02d}", "split": "challenge",
                "lang": lang, "category": cat, "query": s[6 + lang_idx],
                "expected_behavior": expected, "relevance": dict(relevance),
                "citation_query": bool(cite_q),
                "grounding_doc_ids": list(grounding),
                "grounding_source_ids": sorted({by_id[g]["source_id"] for g in grounding}),
                "grounding_authenticity": sorted({by_id[g]["authenticity_status"] for g in grounding}),
                "construction_note": note,
                "provenance": ("authored_sprint08_lane_b_agent; grounded in Sprint06 authentic "
                               "corpus anchors / Gate0 register absence recorded in note"),
                "query_authorship": "Sprint08 Lane B agent (authored trilingual scenarios)",
                "human_reviewed": False, "human_validation": "0",
                "publication_allowed": False,
            })
    assert len(rows) == 156
    assert Counter(r["lang"] for r in rows) == {"en": 52, "pa": 52, "hi": 52}
    assert Counter(r["expected_behavior"] for r in rows) == {"answer": 78, "abstain": 78}
    norms = [_norm(r["query"]) for r in rows]
    assert len(set(norms)) == 156, "duplicate normalised query inside challenge"
    return rows

def leakage_report(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Exact-overlap + near-duplicate check vs all prior dev/eval/challenge sets."""
    prior: Dict[str, str] = {}
    for rel in PRIOR_SETS:
        for line in (REPO / rel).read_text(encoding="utf-8").splitlines():
            if line.strip():
                q = json.loads(line)
                prior[_norm(q["query"])] = f"{rel}:{q['id']}"
    exact = [r["id"] for r in rows if _norm(r["query"]) in prior]
    def toks(t: str) -> set:
        return set(re.findall(r"[^\W_]+", _norm(t), flags=re.UNICODE))
    prior_toks = [(pid, toks(t)) for t, pid in prior.items()]
    worst = (0.0, None, None)
    for r in rows:
        rt = toks(r["query"])
        for pid, pt in prior_toks:
            if rt and pt:
                j = len(rt & pt) / len(rt | pt)
                if j > worst[0]:
                    worst = (j, r["id"], pid)
    return {"prior_sets": PRIOR_SETS, "prior_queries": len(prior),
            "exact_overlap_ids": exact,
            "max_token_jaccard_vs_prior": round(worst[0], 4),
            "max_jaccard_pair": {"challenge_id": worst[1], "prior": worst[2]}}

def build_dataset(data_dir: Path = DATA) -> Dict[str, Any]:
    """FREEZE step: write dataset + manifest. Run before any evaluation."""
    rows = build_queries()
    leak = leakage_report(rows)
    assert not leak["exact_overlap_ids"], leak
    data_dir.mkdir(parents=True, exist_ok=True)
    qpath = data_dir / "challenge_queries.jsonl"
    qpath.write_text("\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True)
                               for r in rows) + "\n", encoding="utf-8")
    now = datetime.now(timezone.utc)
    manifest = {
        "challenge": "lexagent_sprint08_fresh_heldout_challenge",
        "frozen": True,
        "frozen_at_utc": now.isoformat(),
        "freeze_protocol": ("dataset + this manifest written and hashed before any "
                            "evaluation; no tuning on challenge; post-freeze fix+rerun "
                            "is a disclosed regression run, not independent"),
        "evaluation_status_at_freeze": "not_evaluated",
        "queries": len(rows),
        "per_language": dict(Counter(r["lang"] for r in rows)),
        "per_category": dict(Counter(r["category"] for r in rows)),
        "per_category_per_language": {c: n // 3 for c, n in
                                      Counter(r["category"] for r in rows).items()},
        "answer_expected": sum(r["expected_behavior"] == "answer" for r in rows),
        "abstain_expected": sum(r["expected_behavior"] == "abstain" for r in rows),
        "citation_queries_answerable": sum(bool(r["citation_query"] and r["relevance"]) for r in rows),
        "corpus": "Sprint06 authentic 22 docs reused unchanged (data/benchmark_auth_sprint06/corpus.jsonl)",
        "corpus_sha256": _sha(CORPUS_DIR / "corpus.jsonl"),
        "leakage": leak,
        "human_validation": "0/156",
        "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
        "sha256": {"challenge_queries.jsonl": _sha(qpath)},
    }
    (data_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest

def load_challenge(data_dir: Path = DATA):
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    for name, h in manifest["sha256"].items():
        if _sha(data_dir / name) != h:
            raise ValueError(f"sprint08 frozen dataset hash mismatch: {name}")
    rows = [json.loads(l) for l in (data_dir / "challenge_queries.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows, manifest

def _frozen_hashes() -> Dict[str, str]:
    out = {}
    for rel in ("data/benchmark160/manifest.json",
                "data/benchmark_auth_sprint06/corpus_manifest.json",
                "data/fp_challenge_sprint07/manifest.json"):
        man = json.loads((REPO / rel).read_text(encoding="utf-8"))
        base = (REPO / rel).parent
        for name in man["sha256"]:
            p = base / name
            if not p.exists():  # sprint06 graph lives in data/graph_sprint06
                p = REPO / "data" / "graph_sprint06" / name
            out[f"{base.name}/{name}"] = _sha(p)
    return out

SYSTEMS = ["sparse", "dense", "hybrid", "hybrid_graph",
           "hybrid_graph_candidate_sensitivity"]

def run_evaluation(data_dir: Path = DATA, write_results: bool = True) -> Dict[str, Any]:
    """Evaluate ONCE against the frozen challenge. No tuning here."""
    from lexagent.benchmark_sprint03 import SparseBM25, dense_vectors, ndcg_at_k
    from lexagent.benchmark_sprint06 import (HYBRID_CFG, fabricated_citation06,
                                             graph_expand, load_dataset as load06)
    from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank
    from lexagent.legal_embeddings import cosine_similarity
    from lexagent.legal_eval import recall_at_k, reciprocal_rank
    from lexagent.retrieval_sprint05 import citation_rerank, dense_query_text, sparse_query_text
    from lexagent.verification_safeguards_sprint07 import decide_safeguarded

    t0 = time.time()
    queries, manifest = load_challenge(data_dir)  # hash-verifies freeze
    manifest_sha = _sha(data_dir / "manifest.json")
    hashes_before = _frozen_hashes()
    docs, _eval06, _dev06, _man06 = load06()  # hash-verifies sprint06 set
    by_id = {d["id"]: d for d in docs}
    sparse = SparseBM25(docs)
    pairs = json.loads(GRAPH07.read_text(encoding="utf-8"))["retrieval_doc_pairs"]
    verified_pairs = [p for p in pairs if p["status"] == "verified"]

    texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs]
    kinds = ["passage"] * len(docs)
    texts += [q["query"] for q in queries]; kinds += ["query"] * len(queries)
    texts += [dense_query_text(q["query"], HYBRID_CFG) for q in queries]
    kinds += ["query"] * len(queries)
    vecs, dense_info = dense_vectors(texts, kinds)
    doc_vecs = vecs[:len(docs)]
    raw_vec = {q["id"]: vecs[len(docs) + i] for i, q in enumerate(queries)}
    exp_vec = {q["id"]: vecs[len(docs) + len(queries) + i]
               for i, q in enumerate(queries)}

    def rankings(q: Dict) -> Dict[str, List[Tuple[str, float]]]:
        sp = sparse.rank(q["query"])
        dn = sorted(((d["id"], round(cosine_similarity(raw_vec[q["id"]], v), 6))
                     for d, v in zip(docs, doc_vecs)),
                    key=lambda x: (-x[1], x[0]))[:50]
        sq = sparse_query_text(q["query"], HYBRID_CFG)
        sp_exp = sparse.rank(sq)
        dn_exp = sorted(((d["id"], round(cosine_similarity(exp_vec[q["id"]], v), 6))
                         for d, v in zip(docs, doc_vecs)),
                        key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in docs
                 if d["citation"] and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(query=sq, bm25_ranking=sp_exp,
                                       dense_ranking=dn_exp, exact_ranking=exact,
                                       chunk_lookup=lambda c: by_id.get(c), limit=50)
        hy = [(r["chunk_id"], r["rerank_score"]) for r in fused]
        hy = citation_rerank(hy, q["query"], by_id, set())
        return {"sparse": sp, "dense": dn, "hybrid": hy,
                "hybrid_graph": graph_expand(hy, q["query"], verified_pairs),
                "hybrid_graph_candidate_sensitivity": graph_expand(hy, q["query"], pairs)}

    cache = {q["id"]: rankings(q) for q in queries}

    def decide(q, system, layer):
        ranked = cache[q["id"]][system]
        if layer == "safeguarded_sprint07":
            return decide_safeguarded(q["query"], ranked, by_id)["decision"]
        # labelled Sprint06 baseline: citation guard + threshold 0.0
        if fabricated_citation06(q["query"]) or not ranked:
            return "abstain"
        return "answer"

    def mean(vals):
        return round(sum(vals) / len(vals), 4) if vals else None

    def block(system, layer, subset):
        ans = [q for q in subset if q["relevance"]]
        abst = [q for q in subset if q["expected_behavior"] == "abstain"]
        answ = [q for q in subset if q["expected_behavior"] == "answer"]
        ids = {q["id"]: [c for c, _ in cache[q["id"]][system]] for q in subset}
        cite = [q for q in subset if q["citation_query"] and q["relevance"]]
        fp = [q["id"] for q in abst if decide(q, system, layer) == "answer"]
        fn = [q["id"] for q in answ if decide(q, system, layer) == "abstain"]
        return {
            "n": len(subset), "answerable_n": len(ans),
            "abstain_expected_n": len(abst),
            **{f"recall@{k}": mean([recall_at_k(ids[q["id"]], list(q["relevance"]), k)
                                    for q in ans]) for k in (1, 5, 10)},
            "mrr": mean([reciprocal_rank(ids[q["id"]], list(q["relevance"])) for q in ans]),
            "ndcg@10": mean([ndcg_at_k(ids[q["id"]], q["relevance"]) for q in ans]),
            "citation_accuracy": mean([1.0 if ids[q["id"]] and ids[q["id"]][0] in q["relevance"]
                                       else 0.0 for q in cite]),
            "citation_accuracy_n": len(cite),
            "correct_abstention": round(1 - len(fp) / len(abst), 4) if abst else None,
            "fp_count": len(fp), "fn_count": len(fn),
            "fp_rate": round(len(fp) / len(abst), 4) if abst else None,
            "fn_rate": round(len(fn) / len(answ), 4) if answ else None,
            "fp_ids": fp, "fn_ids": fn,
        }

    layers = {}
    for layer in ("safeguarded_sprint07", "baseline_sprint06_guard_threshold0"):
        layers[layer] = {}
        for s in SYSTEMS:
            m = block(s, layer, queries)
            m["by_language"] = {lang: block(s, layer, [q for q in queries if q["lang"] == lang])
                                for lang in ("en", "pa", "hi")}
            m["by_category"] = {cat: block(s, layer, [q for q in queries if q["category"] == cat])
                                for cat in CATEGORY_COUNTS}
            fab = [q for q in queries if q["category"] == "fabricated_citation"]
            m["fabricated_rejection"] = mean(
                [1.0 if decide(q, s, layer) == "abstain" else 0.0 for q in fab])
            layers[layer][s] = m

    hashes_after = _frozen_hashes()
    results = {
        "benchmark": "lexagent_sprint08_fresh_heldout_challenge",
        "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
        "human_validation": "0/156",
        "frozen_at_utc": manifest["frozen_at_utc"],
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "manifest_sha256": manifest_sha,
        "dataset_sha256": manifest["sha256"],
        "rerun_disclosure": ("first evaluation after freeze; no tuning on challenge; "
                             "any later rerun after a code fix is a regression run, "
                             "not an independent held-out measurement"),
        "dense": dense_info,
        "hybrid_config": "sprint05 dict_plus_cite (unchanged); sparse/dense raw-query baselines",
        "graph_pairs": {"verified": len(verified_pairs), "all_incl_candidate": len(pairs),
                        "source": "data/graph_sprint07/graph_sprint07.json retrieval_doc_pairs"},
        "decision_layers": layers,
        "frozen_prior_sets_unchanged": hashes_before == hashes_after,
        "frozen_prior_sha256_before": hashes_before,
        "frozen_prior_sha256_after": hashes_after,
        "per_query_top5": {q["id"]: {s: [c for c, _ in cache[q["id"]][s][:5]]
                                     for s in SYSTEMS} for q in queries},
        "safeguard_decisions_hybrid_graph": {
            q["id"]: decide_safeguarded(q["query"], cache[q["id"]]["hybrid_graph"], by_id)
            for q in queries},
        "runtime_s": round(time.time() - t0, 2),
        "peak_rss_mb_parent": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        "caveats": [
            "Small corpus (22 docs): recall@5/10 and MRR inflated; not comparable to large-corpus retrieval.",
            "Queries/gold authored by Sprint08 Lane B agent (52 trilingual scenarios); human validation 0/156.",
            "13/22 corpus docs are pending-authenticity register excerpts; authenticity carried per doc, never upgraded.",
            "Fabricated-citation rejection is largely the deterministic citation-existence guard, not retrieval.",
            "Decision layer is Sprint07 safeguards (dev-calibrated floor 0.0); nothing was tuned on this challenge.",
        ],
    }
    assert results["frozen_prior_sets_unchanged"]
    if write_results:
        (data_dir / "results.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return results

if __name__ == "__main__":
    import sys
    if "--build" in sys.argv:
        print(json.dumps(build_dataset(), indent=2, ensure_ascii=False))
    else:
        r = run_evaluation()
        print(json.dumps({
            "dense": r["dense"], "frozen_at_utc": r["frozen_at_utc"],
            "evaluated_at_utc": r["evaluated_at_utc"],
            "manifest_sha256": r["manifest_sha256"],
            "frozen_prior_sets_unchanged": r["frozen_prior_sets_unchanged"],
            "safeguarded": {s: {k: v for k, v in m.items()
                                if k not in ("by_language", "by_category")}
                            for s, m in r["decision_layers"]["safeguarded_sprint07"].items()},
            "baseline_fp_fn": {s: [m["fp_count"], m["fn_count"]] for s, m in
                               r["decision_layers"]["baseline_sprint06_guard_threshold0"].items()},
            "runtime_s": r["runtime_s"],
            "peak_rss_mb_parent": r["peak_rss_mb_parent"],
        }, indent=2, ensure_ascii=False))
