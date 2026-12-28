"""Deterministic read-only statutory discovery/staging demo. Offline fixtures only:
no network, no download, no publication, metadata candidates only (Gate 0/Level A unchanged)."""
import json, sys
sys.path.insert(0, ".")
from lexagent.durable_provisions import source_manifest

def main():
    sources = source_manifest()
    assert len(sources) == 3
    for s in sources:
        assert s["source_url"].startswith("https://indiacode.gov.in/")
    print(json.dumps({"mode": "offline_fixture", "network": False, "publication": False,
                      "coverage_verified": False, "status": "metadata_candidate_only",
                      "sources": sources}, indent=2, sort_keys=True))
if __name__ == "__main__":
    main()
