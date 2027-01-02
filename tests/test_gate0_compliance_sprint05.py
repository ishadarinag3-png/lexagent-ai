"""Gate 0 Sprint05 Lane C compliance-pack validation. Offline, stdlib only.

Asserts the drafts in docs/gate0-compliance-sprint05/ stay drafts:
no-send markers, publication_allowed=false, Gate 0 OPEN, required
Babbu-identity placeholders in every permission letter, exact use-scope
topics, and no permission-asserted language anywhere in the pack.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "docs/gate0-compliance-sprint05"
FILES = sorted(PACK.glob("*.md"))
TEXT = {p.name: p.read_text(encoding="utf-8") for p in FILES}
LETTERS = [n for n in TEXT if re.match(r"0[1-5]-permission-request-", n)]

EXPECTED_FILES = {
    "00-README.md",
    "01-permission-request-india-code-legislative-department.md",
    "02-permission-request-punjab-government.md",
    "03-permission-request-supreme-court-of-india.md",
    "04-permission-request-punjab-haryana-high-court.md",
    "05-permission-request-egazette-controller-of-publications.md",
    "06-lawful-alternatives-and-statutory-reuse-note.md",
    "07-privacy-policy-draft.md",
    "08-dpdp-compliance-checklist-and-procedure.md",
    "09-takedown-correction-procedure.md",
    "10-sources-and-verification-log.md",
}
IDENTITY_PLACEHOLDERS = (
    "[BABBU_FULL_LEGAL_NAME]",
    "[BABBU_CAPACITY_AND_ENROLMENT_DETAILS]",
    "[ORGANISATION_LEGAL_NAME_AND_FORM]",
    "[BABBU_POSTAL_ADDRESS]",
    "[BABBU_EMAIL]",
    "[BABBU_PHONE]",
    "[PRODUCT_NAME]",
)
SCOPE_TOPICS = (
    "Research and verification",
    "commercial",
    "Automated access",
    "Attribution",
    "takedown",
)
# Assertive phrases that must never appear (negated forms are worded to
# avoid these substrings entirely, so a plain scan is exact).
FORBIDDEN = (
    "permission granted",
    "permission has been granted",
    "permission obtained",
    "approval granted",
    "we are authorised",
    "we are authorized",
    "licensed to reproduce",
    "gate 0 is closed",
    "gate 0 closed",
    "publication_allowed=true",
    "publication_allowed: true",
    "level a 1",
)


def test_pack_file_set_exact():
    assert {p.name for p in FILES} == EXPECTED_FILES
    assert len(LETTERS) == 5


def test_every_file_is_no_send_draft_gate0_open():
    for name, text in TEXT.items():
        assert "DO NOT SEND" in text, name
        assert "FOR COUNSEL REVIEW ONLY" in text, name
        assert "publication_allowed=false" in text, name
        assert "Gate 0 remains OPEN" in text or "Gate 0 stays OPEN" in text, name
        assert "not legal advice" in text.lower(), name
        assert "Level A 0" in text, name


def test_no_permission_asserted_language():
    for name, text in TEXT.items():
        low = text.lower()
        for phrase in FORBIDDEN:
            assert phrase not in low, f"{name}: forbidden phrase {phrase!r}"


def test_permission_letters_have_identity_placeholders_and_scope():
    for name in LETTERS:
        text = TEXT[name]
        for placeholder in IDENTITY_PLACEHOLDERS:
            assert placeholder in text, f"{name}: missing {placeholder}"
        for topic in SCOPE_TOPICS:
            assert topic.lower() in text.lower(), f"{name}: missing scope {topic}"
        assert "silence as permission" in text, name
        assert "[VERIFY" in text or "[CONFIRM" in text, name


def test_statutory_note_covers_required_provisions():
    text = TEXT["06-lawful-alternatives-and-statutory-reuse-note.md"]
    for provision in (
        "52(1)(q)(i)", "52(1)(q)(ii)", "52(1)(q)(iii)", "52(1)(q)(iv)",
        "52(1)(r)", "52(1)(a)", "52(1)(d)", "17(d)", "2(k)", "s.28",
        "GODL", "link-out",
    ):
        assert provision.lower() in text.lower(), provision


def test_privacy_dpdp_takedown_pack_present():
    privacy = TEXT["07-privacy-policy-draft.md"]
    assert "[GRIEVANCE_OFFICER_NAME_AND_CONTACT]" in privacy
    assert "Data Protection Board" in privacy
    dpdp = TEXT["08-dpdp-compliance-checklist-and-procedure.md"]
    for topic in ("data fiduciary", "consent", "breach", "erasure",
                  "children", "processor"):
        assert topic in dpdp.lower(), topic
    takedown = TEXT["09-takedown-correction-procedure.md"]
    for topic in ("embeddings", "backups", "audit", "counter-notice",
                  "grievance officer"):
        assert topic in takedown.lower(), topic
    assert re.search(r"\d+\s*(hours|days)", takedown)


def test_sources_log_cites_official_urls_with_dates():
    text = TEXT["10-sources-and-verification-log.md"]
    assert "2027-01-02" in text
    for url in (
        "https://indiacode.gov.in/info/term-of-use",
        "https://punjab.gov.in/copyrights/",
        "https://scr.sci.gov.in/scrsearch/?p=pdf_search/footerlinks/cp",
        "https://new.phhc.gov.in/disclaimer",
        "https://egazette.gov.in/Aboutus.aspx",
    ):
        assert url in text, url
