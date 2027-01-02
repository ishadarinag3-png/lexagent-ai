import hashlib, json, subprocess, sys, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import review_package_sprint08 as rp

def test_items_current_counts_and_corrections():
    items = rp.load_items()
    assert len(items) == 500
    from collections import Counter
    assert Counter(i["classification"] for i in items) == {
        "supported":14,"partially-supported":290,"awaiting-human-review":192,
        "contradicted":2,"outdated":2}
    assert sum(1 for i in items if i["proposed_correction"]) == 11
    assert all(i["decision"] == "" and i["publication_allowed"] is False for i in items)
    assert items[0]["classification"] in ("contradicted","outdated")

def test_xss_and_csv_guards():
    html = rp.render_html({"total":0,"counts":{},"batches":[]})
    assert "&quot;" in html and "&#39;" in html and "safeUrl" in html
    assert rp._csv_safe("=1+1").startswith("'=")
    assert rp._csv_safe("@x").startswith("'@")

def test_package_integrity(tmp_path):
    out = tmp_path/"pkg.zip"; m = rp.build(out, tmp_path/"data")
    assert m["total"] == 500 and m["corrections"] == 11
    with zipfile.ZipFile(out) as z:
        names = z.namelist(); assert "index.html" in names and "manifest.json" in names
        man = json.loads(z.read("manifest.json"))
        for name, digest in man["file_sha256"].items():
            assert hashlib.sha256(z.read(name)).hexdigest() == digest
    assert m["zip_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
