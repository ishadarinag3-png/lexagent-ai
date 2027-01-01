# Isolated Gemini smoke — WIF provisioning gate (2027-01-01 IST)

Status: **BLOCKED, no provider call**. GitHub environment `lexagent-isolated-smoke` was created and read back: owner reviewer `ishadarinag3-png`, administrator bypass disabled, exactly one allowed branch `review/controlled-civil-activation-20270101`, zero tags, no environment secrets or variables. Owner self-review remains possible (single owner). Google Cloud Console returned HTTP 403 on inspection and retry. AI Studio free-tier labels alone do not establish that the project is unlinked from billing. No Google IAM, project, API key, billing or schedule settings were changed.

## Required Google configuration — not yet executed

Use only an existing Google project whose billing API confirms `billingEnabled: false` and no billing account. Confirm the exact project number and Gemini model free-tier availability in that project. If any step requires payment, stop. Never use production credentials or enable billing.

1. Inspect existing project IAM and enabled services. Use a dedicated pool `lexagent-smoke`, provider `github-review` and service account `lexagent-smoke-reader`; do not reuse a pool with other providers. Do not create service-account keys.
2. Configure OIDC issuer `https://token.actions.githubusercontent.com` and its default provider audience. Map `google.subject=assertion.sub`, `attribute.repository_id=assertion.repository_id`.
3. Require this exact CEL condition (all conjuncts). Numeric IDs were read from GitHub repository metadata on 2027-01-01. No wildcard branch or repo.
   
   ```cel
   assertion.repository_id == '1513476393' &&
   assertion.repository_owner_id == '328594058' &&
   assertion.ref == 'refs/heads/review/controlled-civil-activation-20270101' &&
   assertion.event_name == 'workflow_dispatch' &&
   assertion.workflow_ref == 'ishadarinag3-png/lexagent-ai/.github/workflows/chief-cloud-agent.yml@refs/heads/review/controlled-civil-activation-20270101' &&
   assertion.environment == 'lexagent-isolated-smoke' &&
   assertion.actor_id == '328594058' &&
   assertion.run_attempt == '1'
   ```
4. Bind only `roles/iam.workloadIdentityUser` on the dedicated service account to `principalSet://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/lexagent-smoke/attribute.repository_id/1513476393`. Grant a custom project role to the service account containing only `apikeys.keys.lookup` and `resourcemanager.projects.get`. No Viewer, Editor, Owner, billing administration, key creation or Secret Manager access. Verify effective IAM incl. inherited grants and provider condition before authorizing. No domain-wide delegation.
5. Use a separate existing/restricted Gemini Developer API key bound to that project, restricted to the Generative Language API. Store only in the protected environment as `LEXAGENT_SMOKE_GEMINI_API_KEY`; never write it to code, PR, logs or chat. No OAuth access-token secret: pinned Google auth action generates a 300-second token for read-only key lookup and billing checks only. No exported credential file.
6. On the repository Actions variables (preflight runs without protected environment), set `LEXAGENT_SMOKE_PROJECT_NUMBER`, `LEXAGENT_SMOKE_WIF_PROVIDER` (full name projects/NUMBER/locations/global/workloadIdentityPools/lexagent-smoke/providers/github-review), `LEXAGENT_SMOKE_WIF_SERVICE_ACCOUNT` (lexagent-smoke-reader@gen-lang-client-NNN.iam.gserviceaccount.com), and `LEXAGENT_SMOKE_MODEL` only after confirming model eligibility. Set `LEXAGENT_SMOKE_READY=true` only once all checks pass. These non-secret values remain unset at this time.
7. First dispatch `chief-cloud-agent.yml` on the exact review branch with mode `discover_models`, run ID `cloud_isolated_gemini_preflight`. This cannot call Gemini. Once ready, dispatch exactly once with run ID `cloud_isolated_gemini_smoke` and approve the protected environment. The guarded script rechecks key binding and live billing before its single fixed synthetic request (16 output tokens, no tools, no fallback or retries). Reset readiness to false after the result; stop if any denial. No publication, scheduling, or deployment.

References: https://cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines ; https://docs.github.com/en/actions/reference/security/oidc ; https://github.com/google-github-actions/auth/tree/9f7340860df7cdfaba9f643d21e26ff0024a5e77 ; https://docs.cloud.google.com/api-keys/docs/reference/rest/v2/keys/lookupKey ; https://docs.cloud.google.com/billing/docs/reference/rest/v1/projects/getBillingInfo .
