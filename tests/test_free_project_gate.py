import importlib.util
from pathlib import Path
import pytest

def load_gate():
    spec=importlib.util.spec_from_file_location("free_gate",Path(__file__).parents[1]/"scripts/confirm-free-gemini.py")
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

BASE={"LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER":"123456","GEMINI_API_KEY":"test-only-not-a-secret","LEXAGENT_FREE_TIER_ONLY":"true"}
def test_verified_project_binding():
    seen=[]
    def request(url,p):
        seen.append(url)
        if "lookupKey" in url: return {"parent":"projects/123456/locations/global","name":"projects/123456/locations/global/keys/key"}
        return {"billingEnabled":False}
    assert load_gate().verify(BASE,request)
    assert len(seen)==2

@pytest.mark.parametrize("billing",[{"billingEnabled":True},{"billingEnabled":False,"billingAccountName":"billingAccounts/example"},{}])
def test_billing_unknown_or_enabled_blocked(billing):
    def request(url,p):
        if "lookupKey" in url: return {"parent":"projects/123456/locations/global","name":"projects/123456/locations/global/keys/key"}
        return billing
    with pytest.raises(RuntimeError): load_gate().verify(BASE,request)

def test_mismatched_key_project_blocked():
    with pytest.raises(RuntimeError): load_gate().verify(BASE,lambda *a:{"parent":"projects/other"})

def test_no_key_no_requests():
    with pytest.raises(RuntimeError): load_gate().verify({},lambda *a: pytest.fail("network must not be called"))
