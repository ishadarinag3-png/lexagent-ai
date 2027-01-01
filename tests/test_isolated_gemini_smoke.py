import importlib.util
from pathlib import Path
import pytest
def load():
    spec=importlib.util.spec_from_file_location("smoke", Path(__file__).parents[1]/"scripts/isolated-gemini-smoke.py")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
BASE={"LEXAGENT_SMOKE_READY":"true","LEXAGENT_SMOKE_MODEL":"gemini-3.5-flash-lite",
      "LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER":"123456","GEMINI_API_KEY":"dummy-not-a-real-key",
      "LEXAGENT_FREE_TIER_ONLY":"true"}
def request(url, params):
    if "lookupKey" in url:
        return {"parent":"projects/123456/locations/global","name":"projects/123456/locations/global/keys/test"}
    return {"billingEnabled":False}
def no_model(*args):
    pytest.fail("must not call a model")
@pytest.mark.parametrize("patch", [
    {"LEXAGENT_SMOKE_READY":"false"},{"LEXAGENT_SMOKE_MODEL":"unknown"},
    {"GOOGLE_API_KEY":"alternate"},{"GEMINI_API_KEY":""},
    {"GOOGLE_GENAI_USE_VERTEXAI":"true"},{"GOOGLE_GEMINI_BASE_URL":"https://example.test"}
])
def test_denied_settings(patch):
    with pytest.raises(RuntimeError):
        load().smoke({**BASE,**patch},request,no_model)
@pytest.mark.parametrize("billing", [{"billingEnabled":True},{"billingEnabled":False,"billingAccountName":"linked"},{}])
def test_denied_billing(billing):
    with pytest.raises(RuntimeError):
        load().smoke(BASE,lambda url,p: request(url,p) if "lookupKey" in url else billing,no_model)
def test_key_mismatch():
    with pytest.raises(RuntimeError):
        load().smoke(BASE,lambda *a: {"parent":"projects/other"},no_model)
def test_exactly_one_synthetic_call():
    seen=[]
    def generate(url,key,body):
        seen.append((url,key,body))
        return {"candidates":[{"content":{"parts":[{"text":"OK"}]}}]}
    mod=load()
    assert mod.smoke(BASE,request,generate)
    assert seen==[(mod.URL,BASE["GEMINI_API_KEY"],mod.BODY)]
    assert "tools" not in mod.BODY
def test_provider_failure_not_retried():
    seen=[]
    def generate(*args):
        seen.append(args); raise RuntimeError("quota")
    with pytest.raises(RuntimeError): load().smoke(BASE,request,generate)
    assert len(seen)==1
def test_missing_credential_cli(monkeypatch,capsys):
    for k in ("GEMINI_API_KEY","LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER","LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN"):
        monkeypatch.delenv(k,raising=False)
    assert load().main()==2
    assert "No model request" in capsys.readouterr().out

def test_cli_transport_single_request_and_no_proxy(monkeypatch, capsys):
    import json
    import io
    mod = load()
    for key, value in {**BASE, "LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN": "fake-oauth"}.items():
        monkeypatch.setenv(key, value)
    for key in ("GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GEMINI_BASE_URL", "GOOGLE_VERTEX_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    seen = []
    class Response(io.BytesIO):
        status = 200
    class Opener:
        def open(self, req, timeout):
            seen.append(req)
            if "lookupKey" in req.full_url:
                result = request(req.full_url, None)
            elif "billingInfo" in req.full_url:
                result = {"billingEnabled": False}
            else:
                result = {"candidates":[{"content":{"parts":[{"text":"OK"}]}}]}
            return Response(json.dumps(result).encode())
    def fake_build(proxy, redirect):
        assert proxy.proxies == {}
        assert redirect.redirect_request(None,None,None,None,None,None) is None
        return Opener()
    monkeypatch.setattr(mod, "build_opener", fake_build)
    assert mod.main() == 0
    assert [r.get_method() for r in seen] == ["GET", "GET", "POST"]
    assert seen[0].get_header("Authorization") == "Bearer fake-oauth"
    assert seen[2].get_header("Authorization") is None
    assert seen[2].get_header("X-goog-api-key") == BASE["GEMINI_API_KEY"]
    assert json.loads(seen[2].data) == mod.BODY
    out = capsys.readouterr().out
    assert "model requests attempted=1" in out
    assert "fake-oauth" not in out and BASE["GEMINI_API_KEY"] not in out
