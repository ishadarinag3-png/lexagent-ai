"""One synthetic Gemini Developer API call, only after verified key/billing binding."""
import importlib.util
import os
from pathlib import Path
import sys

MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
BODY = {"contents": [{"parts": [{"text": "Reply with exactly OK."}]}],
        "generationConfig": {"maxOutputTokens": 16, "temperature": 0}}
def load_gate():
    spec = importlib.util.spec_from_file_location("free_gate", Path(__file__).with_name("confirm-free-gemini.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def smoke(env, request, generate):
    if (env.get("LEXAGENT_SMOKE_READY") != "true"
        or env.get("LEXAGENT_SMOKE_MODEL") != MODEL):
        raise RuntimeError("Missing explicit free model approval")
    load_gate().verify(env, request)
    # Single fixed destination, synthetic prompt, no tools, fallback, retries or client data.
    result = generate(URL, env["GEMINI_API_KEY"], BODY)
    parts = result.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    return any(p.get("text", "").strip() == "OK" and not p.get("thought") for p in parts)

def main():
    env = dict(os.environ)
    if not all(env.get(k) for k in ("GEMINI_API_KEY", "LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER",
                                     "LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN")):
        print("BLOCKED: missing dedicated cloud credential configuration. No model request.")
        return 2
    calls = 0
    try:
        import httpx
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False,
                          transport=httpx.HTTPTransport(retries=0, trust_env=False)) as client:
            def request(url, params):
                r = client.get(url, params=params, headers={"Authorization": "Bearer " + env["LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN"]})
                if r.status_code != 200:
                    raise RuntimeError("Read-only Google verification denied")
                return r.json()
            def generate(url, key, body):
                nonlocal calls
                calls += 1
                r = client.post(url, headers={"x-goog-api-key": key}, json=body)
                if r.status_code != 200:
                    raise RuntimeError("Provider rejected smoke request")
                return r.json()
            ok = smoke(env, request, generate)
    except Exception:
        print(f"BLOCKED: verification or provider request failed; model requests attempted={calls}. No retry.")
        return 2
    print(f"SMOKE {'PASSED' if ok else 'UNEXPECTED_RESPONSE'}: model requests attempted={calls}; no production writes.")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
