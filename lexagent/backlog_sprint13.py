"""Sprint13 Lane D: Civil Pilot-500 backlog taxonomy + evidence batch.

Draft only. ``publication_allowed=false``; Gate 0 OPEN; Level A 0; strict Rs0.
Originals preserved verbatim; nothing here edits the Sprint10 dataset, the
Civil website, or any manuscript. Anchor match = at most partially-supported;
``supported`` requires proposition-level evidence + human review (0 promoted).
India Code was NOT automated-fetched; secondary section text was rejected.

Non-propositional taxonomy (proposal for Babbu, NOT applied as a deletion):
every one of the 500 entries keeps its Sprint10 classification and stays in
the original 500 denominator forever. A second, clearly-labelled
substantive-claim denominator is reported alongside it. No percentage may be
quoted on the substantive denominator without the original beside it.
"""
import hashlib
import re
from collections import Counter

DATE = "2027-01-02"
PUBLICATION_ALLOWED = False
GATE0_STATUS = "OPEN"
LEVEL_A_COUNT = 0

BASELINE_COUNTS = {  # Sprint10, data/sprint10_legal/adjudication_sprint10.json
    "supported": 14,
    "partially-supported": 317,
    "awaiting-human-review": 162,
    "contradicted": 2,
    "outdated": 5,
}
TOTAL = 500

# Benchmark-lane heuristic form-triage of the 162 awaiting entries
# (docs/master-advanced/LEGAL-EVIDENCE-BENCHMARK.md section 1.1). Indicative
# only: classify_form() below recounts per entry; quote its exact output,
# not this table, once run.
BENCHMARK_AWAITING_FORM_TRIAGE = {
    "substantive-proposition": 64,
    "gap-statement-not-located-or-fee-form": 38,
    "specimen-template-checklist": 24,
    "practice-guidance-inference-labelled": 18,
    "mcq-question-assessment": 11,
    "heading-structural": 7,
}  # non-propositional awaiting ~= 98 of 162

TAXONOMY = {
    "substantive-proposition": {
        "terminal": False,
        "definition": "Asserts a legal/factual proposition a primary source "
                      "can support, contradict or date.",
        "verification_route": "Primary anchor, then proposition-level check "
                              "+ human review before 'supported'.",
    },
    "gap-statement-not-located-or-fee-form": {
        "terminal": True,
        "definition": "States that a source/fee/form was not located. True "
                      "or false only as a search record at its date; when "
                      "the source is later located it becomes 'outdated', "
                      "never 'supported'.",
        "verification_route": "Confirm search record; re-check on each "
                              "evidence batch; draft correction when located.",
    },
    "specimen-template-checklist": {
        "terminal": True,
        "definition": "Specimen pleading/template/checklist/assignment text. "
                      "Embedded propositions must be extracted as new "
                      "substantive entries, not verified in place.",
        "verification_route": "Human drafting review (Sim/Babbu); extract "
                              "embedded propositions separately.",
    },
    "practice-guidance-inference-labelled": {
        "terminal": True,
        "definition": "Expressly labelled practice guidance / inference. "
                      "Useful teaching material, not a statement of law.",
        "verification_route": "Keep label visible; human review for "
                              "misleading-as-law risk only.",
    },
    "mcq-question-assessment": {
        "terminal": True,
        "definition": "MCQ stem/option, question or assessment prompt. The "
                      "answer key, if any, is the proposition to verify.",
        "verification_route": "Verify answer key as a substantive entry; "
                              "check option balance separately.",
    },
    "heading-structural": {
        "terminal": True,
        "definition": "Heading, contents line or structural signpost with no "
                      "independent assertion.",
        "verification_route": "None; retained for traceability.",
    },
}
NON_PROPOSITIONAL = frozenset(k for k, v in TAXONOMY.items() if v["terminal"])

# Ordered form rules: first match wins. Deliberately conservative -- a line
# that both asserts law and carries a label stays substantive unless the
# label/form is the whole entry (short, or explicit specimen/question form).
_RULES = [
    ("gap-statement-not-located-or-fee-form", re.compile(
        r"not located|NOT LOCATED|ਨਹੀਂ ਮਿਲਿਆ|ਨਹੀਂ ਮਿਲੀ|tick-owed|"
        r"verify local .* before filing|ਸਥਾਨਕ ਤਸਦੀਕ", re.I)),
    ("mcq-question-assessment", re.compile(
        r"^\s*(ਪ੍ਰਸ਼ਨ|question|MCQ|ਬਹੁ-ਵਿਕਲਪੀ)|\?\s*$|"
        r"^\s*[A-D][.)]\s|ਗਲਤ ਵਿਕਲਪ|ਸਹੀ ਵਿਕਲਪ", re.I)),
    ("specimen-template-checklist", re.compile(
        r"specimen|ਨਮੂਨਾ|ਨਮੂਨੇ|template|checklist|ਚੈੱਕਲਿਸਟ|"
        r"^\s*\[ \]|HYPOTHETICAL|ਕਾਲਪਨਿਕ|assignment|ਅਸਾਈਨਮੈਂਟ|"
        r"^\s*\d+\.\s*That |APPLICATION UNDER|ਮਾਡਲ ਉੱਤਰ", re.I)),
    ("practice-guidance-inference-labelled", re.compile(
        r"practice guidance|ਅਨੁਮਾਨ ਅਤੇ ਅਭਿਆਸ|ਅਭਿਆਸ ਮਾਰਗਦਰਸ਼ਨ|"
        r"\[ਅਨੁਮਾਨ", re.I)),
    ("heading-structural", re.compile(
        r"^\s*\d+(\.\d+)*\s+[^.।]{0,90}[:：]?\s*$|"
        r"^\s*(section|ਭਾਗ|ਅਧਿਆਇ)\s+\d+\s*[:：]?\s*$", re.I)),
]


def classify_form(verbatim_text):
    """Return (form_class, rule_name) for one entry. Pure, deterministic."""
    text = (verbatim_text or "").strip()
    if not text:
        return "heading-structural", "empty"
    for form, pattern in _RULES:
        if pattern.search(text):
            # Long entries that assert law under a heading/label are
            # substantive; form classes are for entries whose form is the
            # whole content. Gap statements are exempt: a long not-located
            # inventory is still a gap statement.
            if form != "gap-statement-not-located-or-fee-form" and len(text) > 420:
                continue
            return form, pattern.pattern[:40]
    return "substantive-proposition", "residual"


def classify_entries(claims):
    """Per-entry classification list for all entries (never deletes any).

    ``claims``: iterable of dicts with claim_id, verbatim_text and a
    classification field (classification_sprint10 preferred).
    """
    entries = []
    for claim in claims:
        form, rule = classify_form(claim.get("verbatim_text", ""))
        entries.append({
            "claim_id": claim["claim_id"],
            "chapter": claim.get("chapter"),
            "classification_sprint10": claim.get(
                "classification_sprint10", claim.get("classification")),
            "form_class_sprint13": form,
            "non_propositional": form in NON_PROPOSITIONAL,
            "rule": rule,
            "publication_allowed": False,
            "level_a": False,
            "human_review_required": True,
        })
    return entries


def summarize(entries):
    """Both denominators, always together. No percentage gaming."""
    total = len(entries)
    nonprop = [e for e in entries if e["non_propositional"]]
    awaiting = [e for e in entries
                if e["classification_sprint10"] == "awaiting-human-review"]
    awaiting_nonprop = [e for e in awaiting if e["non_propositional"]]
    return {
        "original_denominator": total,
        "non_propositional_total": len(nonprop),
        "substantive_denominator": total - len(nonprop),
        "awaiting_total": len(awaiting),
        "awaiting_non_propositional": len(awaiting_nonprop),
        "awaiting_substantive": len(awaiting) - len(awaiting_nonprop),
        "form_counts": dict(Counter(e["form_class_sprint13"] for e in entries)),
        "awaiting_form_counts": dict(
            Counter(e["form_class_sprint13"] for e in awaiting)),
        "rule": "Original 500 denominator is the headline forever; the "
                "substantive denominator is additional disclosure only, "
                "owner-approved before any use in a percentage.",
    }


def render_per_entry_markdown(entries):
    lines = ["| claim_id | chapter | Sprint10 classification | "
             "Sprint13 form class | non-propositional |",
             "|---|---:|---|---|---|"]
    for e in entries:
        lines.append(
            f"| {e['claim_id']} | {e['chapter']} | "
            f"{e['classification_sprint10']} | {e['form_class_sprint13']} | "
            f"{'yes' if e['non_propositional'] else 'no'} |")
    return "\n".join(lines) + "\n"


# --- Sprint13 evidence batch (retrieved 2027-01-02, official sources) ---
SOURCES = {
    "S13-KERALA-REG": {
        "identity": "Registration Act, 1908 (Act XVI of 1908), Kerala "
                    "Registration Department official reproduction, "
                    "updated as to Act 31 of 2013; ss.18, 27, 40, 41, "
                    "42-46 read directly",
        "publisher": "Registration Department, Government of Kerala",
        "url": "https://registration.kerala.gov.in/wp-content/uploads/"
               "2021/05/The-Registration-Act-1908.pdf",
        "retrieval_date": DATE,
        "access_note": "Full text read via text fetch. Central-Act text; "
                       "Punjab state-amendment check still owed. Closes "
                       "Sprint10 's.18(e) clause text not located' and "
                       "'s.46 not excerpt-captured'.",
        "anchors": {
            "s.18(e)": "18. Documents of which registration is optional.- "
                       "Any of the following documents may be registered "
                       "under this Act, namely:- ... (e) wills; and "
                       "(f) all other documents not required by section "
                       "17 to be registered.",
            "s.27": "27. Wills may be presented or deposited at any time.- "
                    "A will may at any time be presented for registration "
                    "or deposited in manner hereinafter provided.",
            "s.46": "46. Saving of certain enactments and powers of "
                    "courts.- (1) Nothing hereinbefore contained shall "
                    "affect ... the power of any court by order to compel "
                    "the production of any will. (2) When any such order "
                    "is made the Registrar shall, unless a true copy of "
                    "the will has already been filed under section 45, "
                    "open the cover and cause a true copy of the will to "
                    "be made and filed in his Book No.3 ...",
        },
    },
    "S13-PHHC-ECOPYING": {
        "identity": "Punjab and Haryana High Court E-Copying & Inspection "
                    "Portal, uncertified-copy page (official)",
        "publisher": "High Court of Punjab and Haryana",
        "url": "https://new.phhc.gov.in/e-copying/uncertified_copy",
        "retrieval_date": DATE,
        "access_note": "Page crawled 2026-12-21; read 2027-01-02. Pinpoints "
                       "the copying rule; district-court copying fees/"
                       "timelines still not located, no figures recorded.",
        "anchors": {
            "Vol V Ch 5": "Grant of copy is subject to Rules and Orders of "
                          "High Court of Punjab and Haryana Volume V "
                          "Chapter 5 Part A and B under the heading of "
                          "Grant of Copies and Translation.",
        },
    },
    "S13-ECOURTS-EFILING30": {
        "identity": "eFiling Services 3.0 User Manual, official district-"
                    "court S3WAAS host (search-index excerpts read, "
                    "labelled as such)",
        "publisher": "eCourts / district judiciary (S3WAAS gov host)",
        "url": "https://cdnbbsr.s3waas.gov.in/s3ec031a04f965818a8533f561"
               "3003c7db/uploads/2026/06/2026060134.pdf",
        "retrieval_date": DATE,
        "access_note": "Search-index excerpts only; no sign-in/CAPTCHA "
                       "attempted. Punjab-district enablement of each "
                       "feature still to confirm locally.",
        "anchors": {
            "objectives": "Objectives include: Register with eFiling "
                          "system; File New Cases; Upload Pleadings; "
                          "E-sign pleading for authentication; Record Oath "
                          "for pleadings; IA filing; Online payments. "
                          "Access via filing.ecourts.gov.in.",
            "s.3.2.5 oath": "3.2.5 Record Oath: This tab allows the "
                            "advocate to record their oath with in-system "
                            "video recording.",
            "s.6.5 epayments": "6.5 ePayments: This menu facilitates the "
                               "online transaction for different court "
                               "payments.",
        },
    },
}
for _src in SOURCES.values():
    _src["excerpt_sha256"] = {
        a: hashlib.sha256(t.encode()).hexdigest()
        for a, t in _src["anchors"].items()}

# Exact proposed movement (human review required; dataset not edited --
# Sprint13 lane may only create its four files, so this is an adjudication
# proposal recorded here and in docs/SPRINT13-LEGAL-BACKLOG.md).
MOVES = [
    {"claim_id": "P500-CH76-N030",
     "from": "awaiting-human-review", "to": "partially-supported",
     "source_id": "S13-ECOURTS-EFILING30",
     "anchors": ["objectives", "s.3.2.5 oath", "s.6.5 epayments"],
     "reason": "Verbatim claim (data entry, filing.ecourts.gov.in, "
               "upload, e-Sign, online court-fee payment, online video "
               "oath) matches manual objectives/3.2.5/6.5 anchor-for-"
               "anchor. Cap: partially-supported; Punjab-district "
               "enablement + proposition check + human review owed."},
    {"claim_id": "P500-CH78-N001",
     "from": "awaiting-human-review", "to": "outdated",
     "source_id": "S13-PHHC-ECOPYING",
     "anchors": ["Vol V Ch 5"],
     "reason": "Gap statement ('copying-agency rule/chapter/number: not "
               "located') superseded: official P&H HC portal pinpoints "
               "Rules and Orders Vol. V Ch. 5 Part A and B. Gap "
               "statements become outdated when located, never supported."},
]
# Already-partial claims gaining the s.18(e)/s.46 anchor; classification
# unchanged, no promotion (benchmark lane list, re-anchored here).
ADDITIONAL_ANCHOR_CANDIDATES = [
    "P500-CH75-N015", "P500-CH75-N064", "P500-CH75-09", "P500-CH75-12",
    "P500-CH75-N032", "P500-CH75-N053", "P500-CH75-N074",
]


def counts_after_moves():
    counts = dict(BASELINE_COUNTS)
    for move in MOVES:
        counts[move["from"]] -= 1
        counts[move["to"]] += 1
    assert sum(counts.values()) == TOTAL
    return counts


DRAFT_CORRECTIONS_SPRINT13 = [
    {"claim_id": "P500-CH78-N001", "kind": "new-draft-correction",
     "text": "Draft correction (human review required): replace 'not "
             "located' with: grant of copies is subject to Rules and "
             "Orders of the High Court of Punjab and Haryana, Volume V, "
             "Chapter 5, Part A and B (Grant of Copies and Translation), "
             "per the official P&H HC e-copying portal. District copying "
             "fees/timelines remain not located; no figures stated.",
     "status": "draft-only-human-review-required-never-auto-publish",
     "publication_allowed": False},
    {"claim_id": "P500-CH76-N030", "kind": "draft-qualification-note",
     "text": "Draft note (human review required): eFiling 3.0 features "
             "are anchored to the official user manual; add 'subject to "
             "enablement in the concerned Punjab district' until local "
             "enablement is confirmed on a primary source.",
     "status": "draft-only-human-review-required-never-auto-publish",
     "publication_allowed": False},
    {"claim_id": "P500-CH76-N026", "kind": "numbering-check-flag-not-asserted",
     "text": "Flag only, NOT a correction: secondary texts consistently "
             "show CPA 2019 s.34 = District Commission jurisdiction, "
             "s.47 = State Commission, s.38 = District procedure. The "
             "claim's State-Commission framing needs a numbering check "
             "against Gazette text before any anchor move or correction "
             "is asserted.",
     "status": "draft-only-human-review-required-never-auto-publish",
     "publication_allowed": False},
]

BLOCKED_ATTEMPTS = [
    "PLRA ss.35/36/44/45/158: Punjab NRI page is title-only; Rural "
    "Development Acts index lists the Act with no section text captured; "
    "all section-text hits secondary (rejected). Settling route: P&H HC "
    "judgment quoting the section, or Punjab Gazette/Revenue text.",
    "CPA 2019 ss.34/38: no official section text located (eGazette/"
    "consumer-affairs searches returned no Act text); secondary rejected; "
    "numbering flag above.",
    "BNSS s.96 operative text: MHA/NCRB index heading only again; "
    "secondary text rejected. Route: eGazette Act 46/2023 per-document.",
    "Rajnesh v Neha (CH76-N047/N025): later SCI judgments citing (2021) "
    "2 SCC 324 located, original official PDF still not located; "
    "reaffirmation dates in claim unverified.",
    "BCI Rules exact sub-rules (CH65-N076): no BCI-official PDF located; "
    "India Code copy not opened (automated-access restriction).",
    "Punjab court-fee/registration-fee/copying schedules: re-searched "
    "P&H HC/Punjab sources; only dated High-Court/Gram-Nyayalaya material "
    "and wrong-jurisdiction charts found. No figures invented or "
    "recorded. Settling document unchanged: Punjab Gazette schedule / "
    "Punjab Registration Dept fee table (Registration Act ss.78-79).",
    "ISA s.5 lex situs: secondary only; s.4 application bar must be read "
    "with s.5 before any promotion.",
    "CH65-09 citation identity: secondary only, not asserted.",
]
