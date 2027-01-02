"""Static + executable preflight checks; no cloud credentials or provider requests."""
import os
from pathlib import Path
import subprocess
import pytest

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/chief-cloud-agent.yml"
TEXT = WORKFLOW.read_text()
PREFLIGHT = TEXT.split("  isolated-preflight:", 1)[1].split("  isolated-smoke:", 1)[0]
LIVE = TEXT.split("  isolated-smoke:", 1)[1]
SCRIPT = "\n".join(line[10:] for line in PREFLIGHT.split("        run: |\n", 1)[1].splitlines() if line.startswith("          "))
VALID = dict(PROJECT_NUMBER="123456", MODEL="gemini-3.5-flash-lite", READY="true",
             WIF_PROVIDER="projects/123456/locations/global/workloadIdentityPools/lexagent-smoke/providers/github-review",
             WIF_SERVICE_ACCOUNT="lexagent-smoke-reader@gen-lang-client-123456.iam.gserviceaccount.com")

@pytest.mark.parametrize("patch,expected", [
    ({}, "true"), ({"READY":""},"false"), ({"MODEL":"other"},"false"),
    ({"PROJECT_NUMBER":"other"},"false"), ({"WIF_PROVIDER":""},"false"),
    ({"WIF_PROVIDER":VALID["WIF_PROVIDER"].replace("123456","654321")},"false"),
    ({"WIF_SERVICE_ACCOUNT":"default@gen-lang-client-123456.iam.gserviceaccount.com"},"false"),
    ({"WIF_SERVICE_ACCOUNT":""},"false"),
])
def test_preflight(tmp_path,patch,expected):
    output = tmp_path / "out"
    proc = subprocess.run(["bash","-e","-c",SCRIPT],env={**os.environ,**VALID,**patch,"GITHUB_OUTPUT":str(output)},capture_output=True,text=True)
    assert proc.returncode == 0
    assert output.read_text() == f"ready={expected}\n"

def test_scope_and_short_lived_credential():
    assert TEXT.count("id-token: write") == 1
    assert "id-token: write" not in PREFLIGHT
    assert "environment: lexagent-isolated-smoke" in LIVE
    assert "github.run_attempt == 1" in PREFLIGHT and "github.actor == github.repository_owner" in PREFLIGHT
    assert "refs/heads/review/controlled-civil-activation-20270101" in PREFLIGHT
    assert "cloud_isolated_gemini_smoke" in LIVE
    assert "google-github-actions/auth@9f7340860df7cdfaba9f643d21e26ff0024a5e77" in LIVE
    assert "access_token_lifetime: 300s" in LIVE
    assert "create_credentials_file: false" in LIVE and "export_environment_variables: false" in LIVE
    assert "cloud-platform.read-only,https://www.googleapis.com/auth/cloud-billing.readonly" in LIVE
    assert "steps.smoke_auth.outputs.access_token" in LIVE
    assert "secrets.LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN" not in TEXT
    assert "secrets.GEMINI_API_KEY" not in LIVE
    assert "pip install" not in LIVE
