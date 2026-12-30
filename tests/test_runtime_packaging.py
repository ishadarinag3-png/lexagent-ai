"""Regression guards for Cloud Run, Docker, Render, and package runtime manifests."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_python_multipart_declared_for_pdf_upload_across_all_manifests():
    for rel in ("requirements.txt", "requirements-cloud.txt", "pyproject.toml", "Dockerfile"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "python-multipart" in text, f"{rel} missing python-multipart required by POST /api/judgments/upload"


def test_render_and_gcloudignore_runtime_safety():
    render = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert 'key: LEXAGENT_FREE_TIER_ONLY\n        value: "true"' in render
    assert 'key: LEXAGENT_ALLOW_PREVIEW\n        value: "false"' in render
    assert 'key: LEXAGENT_TRUST_PROXY\n        value: "true"' in render
    assert 'key: LEXAGENT_REAL_DISPATCH_ENABLED\n        value: "false"' in render

    ignore_lines = {
        ln.strip()
        for ln in (ROOT / ".gcloudignore").read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    }
    for must_exclude in (".env", ".env.*", "data/owner_token.secret", "LexAgent-AI-V2-Frontend-Integration.zip"):
        assert must_exclude in ignore_lines, f".gcloudignore should exclude {must_exclude}"
    for must_keep in ("vendor/", "frontend/", "lexagent/"):
        assert must_keep not in ignore_lines, f".gcloudignore must not exclude {must_keep}"
