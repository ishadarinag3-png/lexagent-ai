import json, collections, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
def load(p): return json.loads((ROOT/p).read_text())
def test_counts_and_total():
    a = load('data/pilot500/adjudication_sprint06.json')
    assert a['total'] == 500 and len(a['claims']) == 500
    assert a['counts_after'] == {'awaiting-human-review':340,'partially-supported':143,'supported':14,'outdated':2,'contradicted':1}
    assert sum(a['counts_after'].values()) == 500
def test_verbatim_preserved_and_no_publish():
    a = load('data/pilot500/adjudication_sprint06.json')
    orig = [json.loads(l) for l in open(ROOT/'data/pilot500/claims.jsonl')]
    assert [c['verbatim_text'] for c in a['claims']] == [c['verbatim_text'] for c in orig]
    assert all(c['publication_allowed'] is False and c['level_a'] is False for c in a['claims'])
    assert a['gate0_status'] == 'OPEN' and a['level_a_count'] == 0
def test_no_forced_supported():
    a = load('data/pilot500/adjudication_sprint06.json')
    new_supported = [c for c in a['claims'] if c['classification_sprint06']=='supported' and c['classification_before']!='supported']
    assert new_supported == []
    moved = [c for c in a['claims'] if c['classification_before']=='awaiting-human-review' and c['classification_sprint06']=='partially-supported']
    assert len(moved) == 82 and all(c['evidence_anchor'] for c in moved)
def test_evidence_auth_manifest():
    e = load('data/pilot500/evidence_auth_sprint06.json')
    assert len(e['register_documents']) == 11
    assert all(len(d['excerpt_sha256'])==64 for d in e['register_documents'])
    assert {b['status'] for b in e['blocked']} <= {'not-located','restricted-terms'}
