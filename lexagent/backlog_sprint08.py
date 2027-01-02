"""Sprint08 Lane A backlog adjudication (draft only, publication_allowed=false).

Reads Sprint07 matrix, applies lawful primary anchors located 2027-01-02
(official Gazette / MHA-NCRB / SCI / court-hosted judgments; India Code was
NOT automated-fetched), writes data/pilot500_sprint08/*.
Anchor/provision match = at most partially-supported. No claim is promoted
to supported in this sprint. Originals preserved verbatim.
"""
import csv, hashlib, json, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATE = "2027-01-02"

SOURCES = {
 "S08-GAZ-RA2025": {
  "identity": "Repealing and Amending Act, 2025 (Act 37 of 2025), Gazette Extraordinary Part II s.1 No.61, 21-12-2025, CG-DL-E-21122025-268699; assent 20-12-2025; ss.1-4 + Second Schedule read in full",
  "publisher": "e-Gazette of India, Legislative Department",
  "url": "https://egazette.gov.in/WriteReadData/2025/268699.pdf",
  "retrieval_date": DATE, "page_crawled": "2026-04-16",
  "anchors": {
   "assent": "Act 37 of 2025 received Presidential assent 20-12-2025, published Gazette Part II s.1 No.61 dated 21-12-2025, CG-DL-E-21122025-268699. No separate commencement clause in ss.1-4 as read.",
   "s.3": "3. Enactments specified in the Second Schedule are amended to the extent and in the manner mentioned in the fourth column thereof.",
   "s.4": "4. Savings: Act shall not affect validity/invalidity/effect/consequences of anything already done or suffered, or any right/title/obligation/liability already acquired, accrued or incurred, or any remedy or proceeding in respect thereof.",
   "CPC s.148A(2)": "Second Schedule (CPC 1908): in s.148A(2), for 'registered post, acknowledgement due' substitute 'speed post with registration and proof of delivery'.",
   "CPC Order V/XXI/XXXIX": "Second Schedule: Order V r.9(3)-(5), Order XXI r.1(2) postal wording substituted with speed post with registration and proof of delivery; Order XXXIX r.3 proviso cl.(a) 'registered post' -> 'speed post with registration'.",
   "ISA ss.3/213/370": "Second Schedule (ISA 1925): (i) s.3(1) figures ', 213' omitted; (ii) section 213 shall be omitted; (iii) s.370(1) words substituted so certificate bar refers to letters of administration; s.370(2)(b) omitted."}},
 "S08-BSA-NCRB": {
  "identity": "Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2023), official MHA/NCRB reproduction; excerpts read ss.1, 28, 141, 168, 169, 170 (Sprint07 read ss.2,3,39(2),56-93)",
  "publisher": "National Crime Records Bureau, Ministry of Home Affairs",
  "url": "https://www.ncrb.mha.gov.in/uploads/SankalanPortal/ChaptersBSA.html",
  "retrieval_date": DATE, "page_crawled": "2027-01-01",
  "anchors": {
   "s.1": "1(1) Bharatiya Sakshya Adhiniyam, 2023; 1(2) applies to all judicial proceedings in or before any Court including Courts-martial, not affidavits nor arbitrator proceedings; 1(3) commencement on Gazette-notified date.",
   "s.28": "28. Entries in books of account, including electronic form, regularly kept in course of business are relevant whenever they refer to a matter into which the Court has to inquire, but shall not alone be sufficient evidence to charge any person with liability.",
   "s.141": "141(1) Judge may ask party proposing evidence how alleged fact, if proved, would be relevant; shall admit if relevant and not otherwise. 141(2)-(3) conditional admissibility / order of proof.",
   "s.168": "168. Judge may ask any question considered necessary, in any form, at any time, of any witness or parties, and order production of any document/thing; judgment must be based on facts declared relevant and duly proved; limits in second proviso (ss.127-136, 151-152, primary evidence).",
   "s.169": "169. Improper admission/rejection of evidence shall not of itself be ground for new trial or reversal if independently sufficient evidence justified decision or rejected evidence ought not to have varied it.",
   "s.170": "170(1) Indian Evidence Act, 1872 repealed. 170(2) application/trial/inquiry/investigation/proceeding/appeal pending immediately before commencement dealt with under IEA 1872 as if BSA had not come into force."}},
 "S08-BSA-COMMENCEMENT": {
  "identity": "MHA Notification S.O. 849(E) dated 23-02-2024 under BSA s.1(3), Gazette CG-DL-E-24022024-252352, as republished in Odisha Gazette Extraordinary No.1275, 30-06-2024 (official State Gazette republication; central Gazette PDF itself not directly opened)",
  "publisher": "Odisha Gazette (republishing MHA notification)",
  "url": "https://ia800801.us.archive.org/33/items/in.gazette.odisha_egaz.2024-06-30.extraordinary-522/extraordinary-522.pdf",
  "retrieval_date": DATE,
  "anchors": {"S.O.849(E)": "S.O. 849(E), 23-02-2024: Central Government appoints 1st July 2024 as date on which BSA 2023 (47 of 2023) provisions shall come into force."}},
 "S08-BNSS-SCI-94-193": {
  "identity": "Supreme Court judgment 2025 INSC 909 quoting BNSS ss.94(1) and 193(3) (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/supremecourt/2022/37889/37889_2022_6_6_62404_Judgement_16-Jul-2025.pdf",
  "retrieval_date": DATE,
  "anchors": {
   "BNSS s.94(1)": "94(1) Court/officer in charge of police station considering production of document, electronic communication including communication devices likely to contain digital evidence, or other thing necessary/desirable for investigation/inquiry/trial/proceeding may issue summons or written order (physical/electronic) to person in whose possession/power it is believed to be, to attend and produce or produce it.",
   "BNSS s.193(3)": "193(3)(i) police report on completion of investigation stating inter alia (i) the sequence of custody in case of electronic device."}},
 "S08-BNSS105-MPHC": {
  "identity": "Madhya Pradesh High Court order M.Cr.C. No.52351-2025 dated 09-12-2025 quoting BNSS s.105 (search-index excerpt read)",
  "publisher": "Madhya Pradesh High Court",
  "url": "https://mphc.gov.in/upload/indore/MPHCIND/2025/MCRC/52351/MCRC_52351_2025_Order_09-12-2025.pdf",
  "retrieval_date": DATE,
  "anchors": {"BNSS s.105": "105. Search of place / taking possession of property, article or thing under Chapter VII or s.185, including list of things seized and signing by witnesses, shall be recorded through audio-video electronic means preferably mobile phone; police officer shall without delay forward recording to District/Subdivisional/Judicial Magistrate first class."}},
 "S08-BNSS230-SCI": {
  "identity": "Supreme Court judgment 2026 INSC 666 (court-hosted copy, MP State Judicial Academy) quoting BNSS s.230 (search-index excerpt read)",
  "publisher": "Supreme Court of India (hosted mphc.gov.in)",
  "url": "https://mpsja.mphc.gov.in/Joti/pdf/LU/13835_2026_4_1507_71905_Judgement_01-Jul-2026.pdf",
  "retrieval_date": DATE,
  "anchors": {"BNSS s.230": "230. Police-report case: Magistrate shall without delay, in no case beyond fourteen days from production/appearance of accused, furnish free of cost to accused and victim (if represented by advocate) copy of police report and other listed documents."}},
 "S08-BNSS329-SOP": {
  "identity": "Official SOP/commentary on new criminal laws (gov.in s3waas) quoting BNSS s.329(1)/(4)(g) (search-index excerpt read; not the Gazette text)",
  "publisher": "Government of India SOP (cdnbbsr.s3waas.gov.in)",
  "url": "https://cdnbbsr.s3waas.gov.in/s3ae1eaa32d10b6c886981755d579fb4d8/uploads/2024/07/202407012142619704.pdf",
  "retrieval_date": DATE,
  "anchors": {"BNSS s.329": "329(1) document purporting to be report under hand of Government scientific expert to whom section applies, on matter/thing duly submitted for examination/analysis/report in proceeding under BNSS, may be used as evidence in inquiry/trial/other proceeding; 329(4)(g) other scientific expert specified/certified by State/Central Government notification."}},
 "S08-SCI-HSA6": {
  "identity": "Vineeta Sharma v Rakesh Sharma (2020) 9 SCC 1, operative paras 137.1-137.3 as quoted in SCI Civil Appeal 5633/2023 order 05-09-2023 (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/supremecourt/2018/32601/32601_2018_13_25_46734_Order_05-Sep-2023.pdf",
  "retrieval_date": DATE,
  "anchors": {"HSA s.6": "137.1 substituted s.6 HSA confers coparcener status on daughter born before/after amendment same as son; 137.2 rights claimable w.e.f. 9-9-2005 with s.6(1) savings for disposition/alienation/partition/testamentary disposition before 20-12-2004; 137.3 right by birth, father need not be living on 9-9-2005."}},
 "S08-SCI-HSA8": {
  "identity": "SCI Civil Appeal 2535/2009 quoting HSA s.8 in full (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/34302.pdf",
  "retrieval_date": DATE,
  "anchors": {"HSA s.8": "8. Property of male Hindu dying intestate devolves (a) firstly Class I Schedule heirs; (b) secondly Class II; (c) thirdly agnates; (d) lastly cognates."}},
 "S08-SCI-HSA14": {
  "identity": "SCI Civil Appeals 5063-5065/2005 quoting HSA s.14(1)-(2) and summarising life-interest vs pre-existing right (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/40179.pdf",
  "retrieval_date": DATE,
  "anchors": {"HSA s.14": "14(1) property possessed by female Hindu, acquired before/after commencement, held as full owner not limited owner. 14(2) s.14(1) does not apply to property acquired by gift/will/instrument/decree/award prescribing restricted estate. Judgment: life interest by will/gift does not crystallise into absolute ownership; ss.14(2)/30 would be otiose otherwise."}},
 "S08-SCI-HSA2": {
  "identity": "SCI judgment 01-05-1991 recording HSA s.2 application (judgment paraphrase, search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/12733.pdf",
  "retrieval_date": DATE,
  "anchors": {"HSA s.2": "Judgment records Act applicable by s.2 not only to Hindus by religion but also Buddhists, Jains, Sikhs and any person not Muslim, Christian, Parsi or Jew; s.2(3) 'Hindu' read accordingly (paraphrase, not full statutory text)."}},
 "S08-SCI-ISA-WILL": {
  "identity": "SCI 2025 INSC 388, Civil Appeal 4312/2025, para 11.2 summarising ISA ss.2(h), 59, 61, 62, 63 (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "http://api.sci.gov.in/supremecourt/2022/39383/39383_2022_13_1503_60392_Judgement_24-Mar-2025.pdf",
  "retrieval_date": DATE,
  "anchors": {
   "ISA s.2(h)": "Will defined s.2(h): legal declaration of intention of testator to be given effect after his death, with respect to his property.",
   "ISA s.59": "59: every person of sound mind, not being a minor, may dispose of property by will.",
   "ISA s.61": "61 states circumstances under which a will is void (judgment summary only; full text not read).",
   "ISA s.63": "63: will signed by testator or mark affixed, or signed by other person in his presence/under direction; attested by at least two witnesses in testator presence, witnessing execution or receiving acknowledgement; witnesses need not attest at same time."}},
 "S08-SCI-ISA222": {
  "identity": "SCI Civil Appeal 6257/2009 quoting ISA s.222 (search-index excerpt read; Special Marriage Act s.21 appears there only as recorded submission, not relied on)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/35482.pdf",
  "retrieval_date": DATE,
  "anchors": {"ISA s.222": "222(1) Probate shall be granted only to an executor appointed by the Will. (2) Appointment may be expressed or by necessary implication."}},
 "S08-SCI-ISA284": {
  "identity": "Krishna Kumar Birla v Rajendra Singh Lodha, Civil Appeal 2277/2008, on ISA s.284 caveatable interest (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/31027.pdf",
  "retrieval_date": DATE,
  "anchors": {"ISA s.284": "Question: caveatable interest within meaning of ISA 1925; judgment records s.284 phraseology = real interest caveator could derive in estate if probate refused (as summarised from High Court holdings discussed)."}},
 "S08-SCI-ISA67": {
  "identity": "SCI judgment 09-05-1956 (1956 SCR 591) headnote on ISA s.67 (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/731.pdf",
  "retrieval_date": DATE,
  "anchors": {"ISA s.67": "Bequest in favour of wife of attesting witness held void by operation of s.67 ISA (headnote; full statutory text not read)."}},
 "S08-SCI-ISA370": {
  "identity": "SCI SLP(C) 12766/1999 recording s.370 succession certificate petition for debts and securities (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/17421.pdf",
  "retrieval_date": DATE,
  "anchors": {"ISA s.370": "Petition under s.370 ISA for succession certificate in respect of debts and securities left by deceased (National Savings Certificates, deposits, savings bank)."}},
 "S08-SCI-CPC16-20": {
  "identity": "SCI Civil Appeal 673/2014 extracting CPC ss.16 and 20 (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/41151.pdf",
  "retrieval_date": DATE,
  "anchors": {
   "CPC s.16": "16. Suits for recovery/partition/mortgage/other right or interest/compensation re immovable property, or recovery of movable property under distraint/attachment, instituted in Court within local limits where property situate; proviso personal-obedience alternative.",
   "CPC s.20": "20. Other suits instituted where defendant resides/carries on business/works for gain, or cause of action arises (excerpt partial)."}},
 "S08-SCI-CPC15": {
  "identity": "Harshad Chiman Lal Modi, Appeal (Civil) 2726/2000, 26-09-2005, summarising CPC ss.15-20 (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/27202.pdf?ref=legal-wires.com",
  "retrieval_date": DATE,
  "anchors": {"CPC s.15": "Judgment summary: s.15 requires suitor to institute suit in court of lowest grade competent to try it; s.16 immovable-property suits where property situate."}},
 "S08-SCI-CPC141": {
  "identity": "SCI Civil Appeal 2619/2002 quoting CPC s.141 with Explanation (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/jonew/judis/37571.pdf",
  "retrieval_date": DATE,
  "anchors": {"CPC s.141": "141. Suit procedure followed as far as applicable in all proceedings in Court of civil jurisdiction. Explanation: 'proceedings' includes Order IX proceedings, does not include any proceeding under Article 226."}},
 "S08-SCI-MUTATION": {
  "identity": "Jitendra Singh v State of MP, SLP(C) 13146/2021 order 06-09-2021, summarising Balwant Singh/Suraj Bhan on mutation (search-index excerpt read)",
  "publisher": "Supreme Court of India",
  "url": "https://api.sci.gov.in/supremecourt/2021/17825/17825_2021_43_17_29827_Order_06-Sep-2021.pdf",
  "retrieval_date": DATE,
  "anchors": {"mutation-fiscal": "Mutation entry does not confer right/title/interest; revenue entry only for fiscal purpose (land revenue collection); neither creates nor extinguishes title, no presumptive value on title; title decided by competent civil court."}},
}

# (regex, source_id, [anchors]) — first match wins; substantive propositions only
RULES = [
 (r"ਧਾਰਾ 284|section 284|284 ਦਾ ਪ੍ਰੋਬੇਟ", "S08-SCI-ISA284", ["ISA s.284"]),
 (r"ਧਾਰਾ 370|s\. ?370|370\([12]\)|Succession Certificate ਸਿਰਫ਼ ਕਰਜ਼ਿਆਂ", "S08-SCI-ISA370", ["ISA s.370"]),
 (r"213.*omit|omit.*213|ਧਾਰਾ 213|section 213|s\. ?213", "S08-GAZ-RA2025", ["ISA ss.3/213/370", "assent"]),
 (r"speed post with registration|148A\(2\)", "S08-GAZ-RA2025", ["CPC s.148A(2)"]),
 (r"Act No\. 37 of 2025.*ਧਾਰਾ 4|Act 37 of 2025.*s\. ?4|\(Savings\)|s\. 4\) ਹੈ|pending.*\[S02\] s\. 4", "S08-GAZ-RA2025", ["s.4"]),
 (r"BSA s\. ?28|ਧਾਰਾ s\.28|BSA.*28 ਅਧੀਨ|section 28.*BSA", "S08-BSA-NCRB", ["s.28"]),
 (r"BSA s\. ?141\(1\)|s\.141\(1\)|s\.141 ਅਨੁਸਾਰ", "S08-BSA-NCRB", ["s.141"]),
 (r"BSA s\. ?168|s\.168 BSA|Section 168 BSA|168 ਅਧੀਨ", "S08-BSA-NCRB", ["s.168"]),
 (r"BSA s\. ?169|s\.169 ਦਾ|Section 169", "S08-BSA-NCRB", ["s.169"]),
 (r"01-07-2024.*S\.O\. 849|BSA.*01-07-2024|ਪ੍ਰਭਾਵੀ ਮਿਤੀ 01-07-2024", "S08-BSA-COMMENCEMENT", ["S.O.849(E)"]),
 (r"170\(2\)|170\(1\) ਅਧੀਨ", "S08-BSA-NCRB", ["s.170"]),
 (r"BSA s\.1\(2\)|s\.1\(2\) ਅਧੀਨ Court", "S08-BSA-NCRB", ["s.1"]),
 (r"BNSS s\. ?94|section 94.*BNSS", "S08-BNSS-SCI-94-193", ["BNSS s.94(1)"]),
 (r"sequence of custody", "S08-BNSS-SCI-94-193", ["BNSS s.193(3)"]),
 (r"BNSS s\. ?105|s\.105 \(audio|105.*audio-video seizure", "S08-BNSS105-MPHC", ["BNSS s.105"]),
 (r"BNSS s\. ?230|s\.230 ਅਧੀਨ", "S08-BNSS230-SCI", ["BNSS s.230"]),
 (r"BNSS s\. ?329 ਅਧੀਨ|BNSS s\. ?329 /", "S08-BNSS329-SOP", ["BNSS s.329"]),
 (r"HSA.*ਧਾਰਾ 6|ਧਾਰਾ 6:.*ਕੋਪਾਰਸਨਰ|Vineeta Sharma|ਕੋਪਾਰਸਨਰ ਦਾ ਦਰਜਾ ਜਨਮ", "S08-SCI-HSA6", ["HSA s.6"]),
 (r"ਧਾਰਾ 8 HSA|HSA ਧਾਰਾ 8|s\. ?8 ਅਧੀਨ ਵੱਖਰੀ|ਧਾਰਾ 8 ਅਧੀਨ ਛੱਡੀ", "S08-SCI-HSA8", ["HSA s.8"]),
 (r"ਧਾਰਾ 14\([12]\)|\[S03\] ਧਾਰਾ 14|14\(1\) ਅਧੀਨ ਪੂਰਨ ਮਾਲਕ|14\(1\):", "S08-SCI-HSA14", ["HSA s.14"]),
 (r"Hindu Succession Act, 1956 \(HSA\) ਲਾਗੂ.*ਧਾਰਾ 2", "S08-SCI-HSA2", ["HSA s.2"]),
 (r"2\(h\)", "S08-SCI-ISA-WILL", ["ISA s.2(h)"]),
 (r"ਧਾਰਾ 59 ਅਧੀਨ|sound disposing mind.*59|\[S01\] ਧਾਰਾ 59", "S08-SCI-ISA-WILL", ["ISA s.59"]),
 (r"s\. ?61\)|ਧਾਰਾ 61\)|undue influence.*61", "S08-SCI-ISA-WILL", ["ISA s.61"]),
 (r"\[S01\] s\. ?63|63\(c\)|ਧਾਰਾ 63|Section 63, Indian Succession", "S08-SCI-ISA-WILL", ["ISA s.63"]),
 (r"ਧਾਰਾ 222|s\. ?222", "S08-SCI-ISA222", ["ISA s.222"]),
 (r"ਧਾਰਾ 67 ISA", "S08-SCI-ISA67", ["ISA s.67"]),
 (r"ਧਾਰਾ 16 CPC|Section 16 CPC|16 CPC ਅਨੁਸਾਰ", "S08-SCI-CPC16-20", ["CPC s.16"]),
 (r"ਧਾਰਾ 20 CPC", "S08-SCI-CPC16-20", ["CPC s.20"]),
 (r"ਧਾਰਾ 15 CPC", "S08-SCI-CPC15", ["CPC s.15"]),
 (r"CPC ਦੀ ਧਾਰਾ 141|section 141.*CPC|141 ਦੀ Explanation", "S08-SCI-CPC141", ["CPC s.141"]),
 (r"ਇੰਤਕਾਲ ਸਿਰਫ਼ ਵਿੱਤੀ|mutation.*fiscal|ਮਲਕੀਅਤ ਨਾ ਬਣਾਉਂਦਾ|ਮਲਕੀਅਤ ਨਹੀਂ ਦਿੰਦਾ", "S08-SCI-MUTATION", ["mutation-fiscal"]),
]

EXCLUDE = re.compile(
 r"not located|ਨਹੀਂ ਮਿਲਿਆ|Practice guidance|ਅਨੁਮਾਨ ਅਤੇ ਅਭਿਆਸ|HYPOTHETICAL|"
 r"^\s*\[ \]|^\s*Section \d+:|^\s*\d+\.\s*That |^\s*\d+\)|Specimen|ਨਮੂਨੇ|"
 r"checklist|ਚੈੱਕਲਿਸਟ|MCQ|ਬਹੁ-ਵਿਕਲਪੀ|^\s*[A-D]\.\s|ਪ੍ਰਸ਼ਨ:|^\s*\d+\.\s*Section|"
 r"fee|ਫ਼ੀਸ|Court Fee|copying|form number|ਫਾਰਮ ਨੰਬਰ|ਜਾਂਚੋ|ਤਸਦੀਕ ਨਹੀਂ ਕੀਤਾ|"
 r"^\s*\d+\.\d+ |APPLICATION UNDER|ਗਲਤ ਵਿਕਲਪ|ਪੰਜਾਬ ਵਿੱਚ ਬਣੀਆਂ|^\[Mandatory|ਉਪ-ਖੰਡਾਂ \(a\)", re.I)

def anchor_for(text):
    if EXCLUDE.search(text):
        return None
    # pure questions / checklist stems excluded (Sprint07 rule)
    if text.strip().endswith("?") or "ਕੀ " in text[:12]:
        return None
    for pat, sid, anchors in RULES:
        if re.search(pat, text, re.I):
            return sid, anchors
    return None

def main():
    src = json.loads((ROOT / "data/pilot500_sprint07/adjudication_sprint07.json").read_text())
    claims, moved, anchored_partial = [], [], []
    for c in src["claims"]:
        n = dict(c)
        n["classification_before_sprint08"] = c["classification_sprint07"]
        n["classification_sprint08"] = c["classification_sprint07"]
        n["reason_sprint08"] = "carried-forward-sprint07-no-new-primary-anchor"
        n["evidence_anchor_sprint08"] = None
        hit = anchor_for(c["verbatim_text"])
        if hit and c["classification_sprint07"] in ("awaiting-human-review", "partially-supported"):
            sid, anchors = hit
            s = SOURCES[sid]
            n["evidence_anchor_sprint08"] = {
                "source_id": sid, "anchors": anchors, "url": s["url"],
                "retrieval_date": s["retrieval_date"],
                "excerpt_sha256": {a: hashlib.sha256(s["anchors"][a].encode()).hexdigest() for a in anchors}}
            if c["classification_sprint07"] == "awaiting-human-review":
                n["classification_sprint08"] = "partially-supported"
                n["reason_sprint08"] = "sprint08-primary-anchor-match-max-partially-supported-human-review-owed"
                moved.append(c["claim_id"])
            else:
                n["reason_sprint08"] = "sprint08-additional-primary-anchor-partial-stands-no-promotion"
                anchored_partial.append(c["claim_id"])
        claims.append(n)
    from collections import Counter
    before = dict(Counter(c["classification_before_sprint08"] for c in claims))
    after = dict(Counter(c["classification_sprint08"] for c in claims))
    order = ["supported", "partially-supported", "awaiting-human-review", "contradicted", "outdated"]
    out = {"dataset": "civil-pilot-500-sprint08-backlog", "date": DATE, "total": 500,
           "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
           "method": "Anchor/provision match = max partially-supported; supported requires proposition-level evidence + human review (0 promoted). Specimen/template, MCQ/question stems, checklists, practice-guidance/inference-labelled, not-located inventory and fee-blocked lines excluded from anchor moves. India Code not automated-fetched.",
           "counts_before": {k: before.get(k, 0) for k in order},
           "counts_after": {k: after.get(k, 0) for k in order},
           "moved_claim_ids": moved, "moved_count": len(moved),
           "partial_additional_anchor_ids": anchored_partial,
           "partial_additional_anchor_count": len(anchored_partial),
           "claims": claims}
    d = ROOT / "data/pilot500_sprint08"; d.mkdir(parents=True, exist_ok=True)
    (d / "adjudication_sprint08.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    with open(d / "adjudication_sprint08.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["claim_id", "chapter", "language", "classification_before_sprint08",
                    "classification_sprint08", "reason_sprint08", "evidence_source_sprint08",
                    "evidence_anchors_sprint08", "publication_allowed", "level_a"])
        for c in claims:
            a = c["evidence_anchor_sprint08"] or {}
            w.writerow([c["claim_id"], c["chapter"], c["language"], c["classification_before_sprint08"],
                        c["classification_sprint08"], c["reason_sprint08"], a.get("source_id", ""),
                        ";".join(a.get("anchors", [])), False, False])
    evidence = {"date": DATE, "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
        "note": "Excerpt SHA-256 is hash of stored excerpt text only, not official document bytes. Search-index excerpts labelled as such; Gazette Act 37/2025 and BSA NCRB page read directly via text fetch.",
        "sources": {sid: {**s, "excerpt_sha256": {a: hashlib.sha256(t.encode()).hexdigest()
                    for a, t in s["anchors"].items()}} for sid, s in SOURCES.items()},
        "fee_recheck": {"date": DATE, "result": "not-located",
            "detail": "Punjab court-fee schedule, Punjab registration-fee table and district copying charges searched on punjab.gov.in / highcourtchd.gov.in 2027-01-02. Results: Pondicherry Revenue citizen charter hosted on rcms.punjab.gov.in (wrong jurisdiction, rejected), individual e-registration receipt, RCMS dashboard average fee, Gram Nyayalaya Rules 2010 fees (wrong forum for district civil copying/court-fee schedule), secondary calculators/tables with no official copy reached. No figures invented; fee-blocked claims stay awaiting."},
        "not_located_attempts": [
            "Consolidated HSA/ISA/CPC official text outside India Code: not located; SCI judgments quoting provisions used instead, labelled paraphrase where applicable.",
            "Shariat Application Act 1937 s.2 agricultural-land carve-out text: not located in SCI excerpts read; claims stay awaiting.",
            "Special Marriage Act ss.21/21A text: only recorded counsel submission in SCI excerpt; not relied on, claims stay awaiting.",
            "Registration Act s.18(e) will clause and ss.42-46 deposit text: only general s.18 optional-registration summary located; clause text not located, claims stay awaiting.",
            "Punjab Land Revenue Act ss.34-36/44/45/158 text: not located on Punjab Govt/P&H excerpts read; mutation-fiscal proposition anchored via SCI instead.",
            "Punjab court-fee/registration-fee/district copying schedules: not located (see fee_recheck).",
            "BNSS ss.96/329 full Gazette text: s.96 not located; s.329 via official SOP quotation only."],
        "partial_contradicted_outdated_recheck": {
            "partially_supported_247": f"{len(anchored_partial)} partial claims gained an additional Sprint08 primary anchor; 0 promoted to supported.",
            "contradicted_2": "CH76-18 and CH76-N017 stand (Bankers' Books Gazette s.9(1)-(3) only, Sprint07). No new contradicted found in Sprint08 anchors.",
            "outdated_2": "CH78-04/08 stand outdated; BSA ss.28/141/168/169/170 now also located, inventory tailoring still owed."}}
    (d / "evidence_sprint08.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=1))

    # Second-pass recheck of all 11 Sprint07 draft corrections (draft-only).
    verdicts = {
     "P500-CH65-03": ("revise", "Sprint08 Gazette Act 37/2025 confirms s.148A(2) speed-post text only; accompaniments still not in s.148A(1). Narrow draft per Sprint05: affidavit already qualified 'per local rules' in claim.",
        "Draft correction (human review required): attribute vakalatnama and filing-counter/registry requirements to local rules/practice, not to CPC s.148A(1) itself, which only confers the right to lodge a caveat. (Affidavit already qualified per local rules in the claim; no change needed there.)"),
     "P500-CH65-17": ("confirm", "Sprint08 read Act 37/2025 s.4 in full Gazette text: general savings (validity of anything already done, rights accrued, remedy/proceeding), no express validation of every RPAD caveat service. Correction stands verbatim.", None),
     "P500-CH75-20": ("revise", "BSA ss.67-70 text located Sprint07 (NCRB). Compressed ss.68-69 draft replaced with full mapping per Sprint05 reasoning.", 
        "Draft correction (human review required): map BSA s.67 (attesting-witness rule; registered-document proviso 'not being a will'), s.68 (no attesting witness found), s.69 (admission of execution by party), s.70 (denial/non-recollection by attesting witness) separately instead of compressed 's.68 double condition / s.69 not applicable to testator' wording."),
     "P500-CH76-06": ("confirm", "No Sprint08 evidence displaces Gazette Act 15/2026 s.8(2)(a)-(c) pinpoint (Sprint07). Correction stands.", None),
     "P500-CH76-10": ("confirm", "Same s.8(2)(a)-(c) pinpoint; stands.", None),
     "P500-CH76-17": ("confirm", "Gazette s.9(2) 'three clear days exclusive of bank holidays, unless Court otherwise directs' stands; no contrary Sprint08 evidence.", None),
     "P500-CH76-18": ("confirm", "Contradicted stands: s.9(1)-(3) only, no s.9(4); s.10 costs. No Sprint08 evidence to contrary.", None),
     "P500-CH78-03": ("revise", "Qualification direction stands; 'most are shall/may-presume' too vague. Revised draft enumerates by category anchored to s.2(1)(b)/(h)/(l) definitions, s.86(2)(b) and s.90 no-presumption rules (Sprint05/07 BSA text).",
        "Draft correction (human review required): replace blanket ss.78-93 presumption wording with enumerated categories anchored to BSA s.2(1)(b)/(h)/(l): (i) may-presume sections, (ii) shall-presume sections, (iii) no-presumption rules - s.86(2)(b) (non-secure records/signatures) and s.90 (no presumption as to sender); state none located is expressed as conclusive proof. Human reviewer to verify each section's category against BSA text before use."),
     "P500-CH78-04": ("revise", "Outdated limb stands and widens: BSA ss.28/141/168/169/170 also located Sprint08. Generic draft still ignores Registration/Punjab Land Revenue/RTI/CPC/BNSS limbs and this claim's 77(a),(c),(d),(f) list; tailored draft below.",
        "Draft correction (human review required): update not-located inventory per limb - BSA ss.28, 60, 77(a),(c),(d),(f), 88(2), 141, 168, 169, 170 and Schedule Part B text located (Sprint04/07/08); retain not-located only for case law and Registration/Punjab Land Revenue/RTI/CPC/BNSS detailed procedure limbs until separately sourced."),
     "P500-CH78-08": ("confirm", "Pure not-located inventory superseded by located BSA text; Sprint08 locations (ss.28/141/168/169/170) reinforce, correction stands.", None),
     "P500-CH76-N017": ("confirm", "Contradicted stands: Bankers' Books Act 2026 s.9(1)-(3) only (Gazette CG-DL-E-13082026-275446, Sprint07); costs execution s.10(3).", None),
    }
    prev = json.loads((ROOT / "data/pilot500_sprint07/corrections_status_sprint07.json").read_text())
    cls08 = {c["claim_id"]: c["classification_sprint08"] for c in claims}
    corr = []
    for c in prev["corrections"]:
        v, why, revised = verdicts[c["claim_id"]]
        corr.append({"claim_id": c["claim_id"], "sprint07_draft_correction": c["draft_correction"],
            "sprint08_verdict": v, "sprint08_reasoning": why,
            "draft_correction_sprint08": revised or c["draft_correction"],
            "classification_sprint08": cls08[c["claim_id"]],
            "status": "draft-only-human-review-required-never-auto-publish",
            "publication_allowed": False})
    from collections import Counter as _C
    vc = _C(c["sprint08_verdict"] for c in corr)
    (d / "corrections_status_sprint08.json").write_text(json.dumps(
        {"date": DATE, "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
         "counts": {"confirm": vc.get("confirm", 0), "revise": vc.get("revise", 0),
                    "withdraw": vc.get("withdraw", 0), "total_draft_corrections": len(corr)},
         "corrections": corr}, ensure_ascii=False, indent=1))
    print(out["counts_before"], "->", out["counts_after"], "moved", len(moved), "partial-anchored", len(anchored_partial))
    print(moved)

if __name__ == "__main__":
    main()
