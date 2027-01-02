import csv, hashlib, json, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
def load(p): return json.loads((ROOT / p).read_text())
VALID = {'supported', 'partially-supported', 'awaiting-human-review', 'contradicted', 'outdated'}

def test_counts_sum_500_and_movement():
    a = load('data/pilot500_sprint07/adjudication_sprint07.json')
    assert a['total'] == 500 and len(a['claims']) == 500
    assert a['counts_before'] == {'supported': 14, 'partially-supported': 143,
        'awaiting-human-review': 340, 'contradicted': 1, 'outdated': 2}
    assert a['counts_after'] == {'supported': 14, 'partially-supported': 247,
        'awaiting-human-review': 235, 'contradicted': 2, 'outdated': 2}
    assert sum(a['counts_before'].values()) == sum(a['counts_after'].values()) == 500
    assert a['moved_count'] == 105 and len(a['moved_claim_ids']) == 105

def test_verbatim_preserved_vs_pilot500():
    a = load('data/pilot500_sprint07/adjudication_sprint07.json')
    orig = load('data/pilot500/adjudication_sprint06.json')['claims']
    assert [c['claim_id'] for c in a['claims']] == [c['claim_id'] for c in orig]
    assert [c['verbatim_text'] for c in a['claims']] == [c['verbatim_text'] for c in orig]
    assert all(c['classification_before_sprint07'] == o['classification_sprint06']
               for c, o in zip(a['claims'], orig))

def test_classifications_valid_no_forced_supported_no_publish():
    a = load('data/pilot500_sprint07/adjudication_sprint07.json')
    assert {c['classification_sprint07'] for c in a['claims']} <= VALID
    # anchor match never earns supported; no new supported, no demotions of supported
    assert not [c for c in a['claims'] if c['classification_sprint07'] == 'supported'
                and c['classification_before_sprint07'] != 'supported']
    moved = [c for c in a['claims'] if c['classification_sprint07'] != c['classification_before_sprint07']]
    assert len(moved) == 105
    assert all(c['classification_before_sprint07'] == 'awaiting-human-review' for c in moved)
    assert all(c['evidence_anchor_sprint07'] and c['evidence_anchor_sprint07']['anchors'] for c in moved)
    assert all(c['publication_allowed'] is False and c['level_a'] is False
               and c['human_review_required'] is True for c in a['claims'])
    assert a['publication_allowed'] is False and a['gate0_status'] == 'OPEN' and a['level_a_count'] == 0

def test_evidence_provenance_hashes():
    e = load('data/pilot500_sprint07/evidence_sprint07.json')
    a = load('data/pilot500_sprint07/adjudication_sprint07.json')
    for src in e['sources'].values():
        assert src['url'].startswith('http') and src['retrieval_date']
        for anchor, excerpt in src['anchors'].items():
            assert src['excerpt_sha256'][anchor] == hashlib.sha256(excerpt.encode()).hexdigest()
    for c in a['claims']:
        anc = c['evidence_anchor_sprint07']
        if anc:
            src = e['sources'][anc['source_id']]
            assert anc['url'] == src['url']
            for anchor, h in anc['excerpt_sha256'].items():
                assert src['excerpt_sha256'][anchor] == h
    assert e['fee_recheck']['result'] == 'not-located'

def test_corrections_draft_only():
    d = load('data/pilot500_sprint07/corrections_status_sprint07.json')
    assert d['counts'] == {'sprint05_confirm': 6, 'sprint05_revise': 4,
                           'new_sprint07': 1, 'total_draft_corrections': 11}
    assert len(d['corrections']) == 11
    assert all(c['publication_allowed'] is False and 'draft-only' in c['status']
               and c['draft_correction'] for c in d['corrections'])
    new = [c for c in d['corrections'] if c['claim_id'] == 'P500-CH76-N017']
    assert new and new[0]['classification_sprint07'] == 'contradicted'

def test_csv_matches_json():
    rows = list(csv.DictReader(open(ROOT / 'data/pilot500_sprint07/adjudication_sprint07.csv')))
    a = load('data/pilot500_sprint07/adjudication_sprint07.json')
    assert len(rows) == 500
    assert [r['claim_id'] for r in rows] == [c['claim_id'] for c in a['claims']]
    assert [r['classification_sprint07'] for r in rows] == [c['classification_sprint07'] for c in a['claims']]
