# Phase 1 metadata authentication blocker — offline repair (2027-01-02)

Scope: Draft PR #52 only; no new dispatch, inference, billing or IAM change,
credential read/write, deployment, schedule change or merge.

## Observed evidence and limits

Preflight run [53293752634](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53293752634)
at bf4786f5a0ea2d0c2a87114f6df08032f9d6c112 returned
`blocked_model_metadata_check`, exit 2, 0 generation requests and 0 tokens.
The WIF step passed and the old runner reached metadata only after
`confirm-free-gemini.verify` completed. That proves the key lookup and
unlinked billing checks passed at the time of the run, not that this was
the intended replacement key. The live job was skipped.

The original catch-all discarded the HTTP status and error category.
The historical receipt cannot distinguish a revoked/stale secret, new-key
activation, a permission/service restriction, model unavailability, quota,
or network/TLS/response parsing. No exact authentication root cause can
be reconstructed from that receipt. Do not claim the replacement live
credential works until an independently authorized preflight proves it.

Google AI Studio's [API key documentation](https://ai.google.dev/gemini-api/docs/api-key)
describes service-account-bound authorization keys, their default Gemini
restriction, and a possible activation delay. Google's [API key best
practices](https://cloud.google.com/docs/authentication/api-keys-best-practices)
recommend the API-key HTTP header instead of URL query parameters.
The [models GET reference](https://ai.google.dev/api/models#get) documents
the metadata endpoint. The existing fixed endpoint and header are compatible
with both credential types per these docs; switching to an OAuth bearer
token would test a different identity, not the replacement key. Do not
implement that fallback or auto-select an alternate model.

## Changes

- Preserve the public boolean `verify()` contract; add `verify_binding()`
  to retrieve the validated non-secret resource name already returned by
  Google `keys:lookupKey`. Reject absent or malformed key resource names.
  No added control-plane call or privilege.
- After successful parent/billing checks, record a SHA-256 of the *resource
  name* (not the credential); this lets the owner compare the observed
  resource against the intended replacement key's management identifier.
  This is not proof of restrictions, service account IAM, or quota. It
  cannot independently certify rotation unless compared against the expected
  identifier.
- Reject malformed pasted credentials before networking; never silently
  strip or change the credential. Retain fixed TLS endpoint, header-only
  model authentication, no proxy, no redirect, no retries and no fallback.
- Preserve bounded, allowlisted HTTP status/category and Google ErrorInfo
  reason/status where recognized; never emit provider messages, arbitrary
  metadata, exception text, request headers or credential values. Reject
  malformed/oversized metadata; filter success receipt fields.
- Preserve pinned model, unlinked billing gate, explicit WIF, immutable
  authorization checks, no-generation operation and existing live safeguards.
  No workflow or configuration/policy file changed.
- The same protected manual workflow still needs separate approval and
  reviewed commit promotion before any subsequent preflight. Existing
  activation branch and default branch remain unchanged.

## Offline validation and later owner action

New stdlib suite `python -m unittest discover -s tests -p test_phase1_metadata_auth.py -v`
(14 tests) uses synthetic credentials and injected responses/stdlib opener
stubs. No real model networking. Tests include HTTP 401/403/404/429,
redirect, TLS, malformed responses, old/new credential header transport,
malformed binding, billed/unlinked mismatch, and secret suppression.
The full CI regression and audit must be checked after the draft update.

A separately authorized future zero-generation preflight should compare
`key_resource_name_sha256` with SHA-256 of the expected management resource
name (UTF-8, no trailing newline) shown by authorized Cloud key metadata.
Example for a **non-secret resource name only**:

```python
import hashlib
resource = "projects/287835767854/locations/global/keys/REPLACEMENT_KEY_ID"
print(hashlib.sha256(resource.encode("utf-8")).hexdigest())
```

Never hash or paste the actual secret here. Do not grant additional IAM
solely to get a richer receipt. If live metadata still fails, use the
new category to investigate the exact owner-side issue without relaxing
billing or model policy. 401: check correct secret, rotation/activation;
403: restrictions, bound account and service access (least privilege);
404: pinned model availability; 429: quota; TLS/transport: secure network.
Unknown errors remain blocked. Preflight success is not live agent
activation, and no request is authorized for generation by this patch.
