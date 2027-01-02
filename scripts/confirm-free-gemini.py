"""Fail closed before Gemini: Google key binding and billing-disabled project.
Read-only ADC required; no credential output, billing mutations or inference.
"""
import os
import re
import sys

def verify_binding(env, request):
    """Return the verified non-secret key resource name, not its credential string."""
    project=env.get("LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER","")
    key=env.get("GEMINI_API_KEY","")
    if (not re.fullmatch(r"[0-9]{4,30}",project) or not key or
        env.get("LEXAGENT_FREE_TIER_ONLY")!="true" or env.get("GOOGLE_API_KEY") or
        env.get("GOOGLE_GENAI_USE_VERTEXAI","").lower() in {"1","true","yes"} or
        env.get("GOOGLE_GEMINI_BASE_URL") or env.get("GOOGLE_VERTEX_BASE_URL")):
        raise RuntimeError("Dedicated free project/key not configured")
    result=request("https://apikeys.googleapis.com/v2/keys:lookupKey",{"keyString":key})
    prefix=f"projects/{project}/locations/global"
    name=result.get("name")
    if (result.get("parent")!=prefix or not isinstance(name, str) or
        not re.fullmatch(re.escape(prefix)+r"/keys/[A-Za-z0-9_-]{1,128}", name)):
        raise RuntimeError("Key binding not confirmed")
    billing=request(f"https://cloudbilling.googleapis.com/v1/projects/{project}/billingInfo",None)
    if billing.get("billingEnabled") is not False or billing.get("billingAccountName"):
        raise RuntimeError("Billing disabled and unlinked state not confirmed")
    return name

def verify(env, request):
    # Preserve the existing boolean contract for other callers.
    verify_binding(env, request)
    return True

def main():
    try:
        import google.auth
        from google.auth.transport.requests import Request
        import httpx
        # No ambient default credentials or cloud metadata service probes.
        # Owner must explicitly provision a read-only credential file.
        credential_file=os.environ.get("LEXAGENT_FREE_PROJECT_READONLY_CREDENTIAL_FILE","")
        if not credential_file or not os.environ.get("GEMINI_API_KEY") or not os.environ.get("LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER"):
            raise RuntimeError("Explicit key, project and read-only credential file required")
        credentials,_=google.auth.load_credentials_from_file(credential_file,scopes=["https://www.googleapis.com/auth/cloud-platform.read-only","https://www.googleapis.com/auth/cloud-billing.readonly"])
        credentials.refresh(Request())
        def request(url,params):
            with httpx.Client(timeout=10,follow_redirects=False,trust_env=False) as c:
                r=c.get(url,params=params,headers={"Authorization":"Bearer "+credentials.token})
                r.raise_for_status()
                return r.json()
        verify(os.environ,request)
    except Exception:
        print("BLOCKED: dedicated Gemini project billing/key binding not confirmed. No model request.")
        return 2
    print("CONFIRMED: key bound to designated billing-disabled, unlinked project; model quota still requires a separate smoke test.")
    return 0

if __name__=="__main__": sys.exit(main())
