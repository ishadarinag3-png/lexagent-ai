/**
 * LexAgent owner task submission client (server-only, Phase 3).
 * Separate narrow credentials: LEXAGENT_TASK_SUBMIT_TOKEN (propose only) and
 * LEXAGENT_TASK_APPROVE_TOKEN (approve/reject/pause/cancel only). The read
 * token is never expanded; no token is returned or logged. Mocked execution
 * on LexAgent side by default — no credits consumed.
 */
import { distinctLexAgentTokens, validateLexAgentServiceUrl } from './lexagent-status.server';

export interface LexAgentTaskEnv {
  [key: string]: string | undefined;
  LEXAGENT_SERVICE_URL?: string;
  LEXAGENT_TASK_SUBMIT_TOKEN?: string;
  LEXAGENT_TASK_APPROVE_TOKEN?: string;
  LEXAGENT_READ_TOKEN?: string;
}

export type TaskAction = 'approve' | 'reject' | 'pause' | 'cancel';
export type LexAgentTaskResult =
  | { state: 'not_configured' }
  | { state: 'unavailable'; upstreamStatus: number | null }
  | { state: 'ok'; upstreamStatus: number; task: Record<string, unknown> };

const TASK_SCALARS = ['id', 'status', 'instruction', 'created_at', 'updated_at', 'completed_at', 'created'] as const;

export function sanitizeLexAgentTask(input: unknown): Record<string, unknown> {
  const t = (input ?? {}) as Record<string, unknown>;
  const out: Record<string, unknown> = {};
  for (const f of TASK_SCALARS) {
    const v = t[f];
    if (typeof v === 'string' || typeof v === 'boolean' || v === null) out[f] = v;
  }
  if (typeof t.content_hash === 'string' && /^[a-f0-9]{64}$/.test(t.content_hash)) out.content_hash = t.content_hash;
  const plan = (t.plan ?? {}) as Record<string, unknown>;
  out.plan = {
    selected_agents: Array.isArray(plan.selected_agents)
      ? plan.selected_agents.filter((a) => typeof a === 'string').slice(0, 21)
      : [],
    tasks: Array.isArray(plan.tasks)
      ? plan.tasks.slice(0, 30).map((row) => {
          const r = (row ?? {}) as Record<string, unknown>;
          return {
            key: typeof r.key === 'string' ? r.key : null,
            agent: typeof r.agent === 'string' ? r.agent : null,
            title: typeof r.title === 'string' ? r.title : null,
            kind: typeof r.kind === 'string' ? r.kind : null,
          };
        })
      : [],
  };
  for (const section of ['estimated', 'actual'] as const) {
    const s = (t[section] ?? {}) as Record<string, unknown>;
    out[section] = {
      tokens: typeof s.tokens === 'number' ? s.tokens : 0,
      cost_inr: typeof s.cost_inr === 'number' ? s.cost_inr : 0,
      ...(section === 'actual' ? { credits: typeof s.credits === 'number' ? s.credits : 0 } : {}),
    };
  }
  const report = (t.report ?? {}) as Record<string, unknown>;
  const tests = (report.test_results ?? {}) as Record<string, unknown>;
  out.report = {
    executor: typeof report.executor === 'string' ? report.executor : null,
    summary: typeof report.summary === 'string' ? report.summary.slice(0, 500) : null,
    steps: Array.isArray(report.steps)
      ? report.steps.slice(0, 30).map((row) => {
          const r = (row ?? {}) as Record<string, unknown>;
          return {
            key: typeof r.key === 'string' ? r.key : null,
            agent: typeof r.agent === 'string' ? r.agent : null,
            status: typeof r.status === 'string' ? r.status : null,
            summary: typeof r.summary === 'string' ? r.summary.slice(0, 300) : null,
          };
        })
      : [],
    revision: typeof report.revision === 'string' && /^[a-f0-9]{40}$/.test(report.revision) ? report.revision : null,
    metrics: Array.isArray(report.metrics) ? report.metrics.slice(0, 21).map((row) => {
      const source = (row ?? {}) as Record<string, unknown>;
      const metrics: Record<string, number> = {};
      for (const key of ['files_sampled', 'unit_test_files', 'files_scanned', 'findings_count']) {
        const n = source[key];
        if (typeof n === 'number' && Number.isSafeInteger(n) && n >= 0 && n <= 10000000) metrics[key] = n;
      }
      return metrics;
    }) : [],
    test_results: {
      mocked: tests.mocked === true,
      passed: typeof tests.passed === 'number' ? tests.passed : 0,
      failed: typeof tests.failed === 'number' ? tests.failed : 0,
    },
  };
  return out;
}

async function call(
  env: LexAgentTaskEnv,
  token: string | undefined,
  path: string,
  init: RequestInit,
  fetchImpl: typeof fetch
): Promise<LexAgentTaskResult> {
  const base = validateLexAgentServiceUrl(env.LEXAGENT_SERVICE_URL);
  if (!base || !token?.trim() || !distinctLexAgentTokens(env)) return { state: 'not_configured' };
  try {
    const res = await fetchImpl(new URL(path, base).toString(), {
      ...init,
      headers: { Authorization: `Bearer ${token.trim()}`, 'Content-Type': 'application/json' },
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(8000),
    });
    if (!res.ok) return { state: 'unavailable', upstreamStatus: res.status };
    return { state: 'ok', upstreamStatus: res.status, task: sanitizeLexAgentTask(await res.json()) };
  } catch {
    return { state: 'unavailable', upstreamStatus: null };
  }
}

export function submitLexAgentTask(
  instruction: string,
  idempotencyKey: string,
  env: LexAgentTaskEnv = process.env,
  fetchImpl: typeof fetch = fetch
): Promise<LexAgentTaskResult> {
  return call(env, env.LEXAGENT_TASK_SUBMIT_TOKEN, '/api/service/tasks',
    { method: 'POST', body: JSON.stringify({ instruction, idempotency_key: idempotencyKey }) }, fetchImpl);
}

export function getLexAgentTask(
  taskId: string,
  env: LexAgentTaskEnv = process.env,
  fetchImpl: typeof fetch = fetch
): Promise<LexAgentTaskResult> {
  if (!/^[a-zA-Z0-9_-]{1,120}$/.test(taskId)) return Promise.resolve({ state: 'unavailable', upstreamStatus: null });
  const token = env.LEXAGENT_READ_TOKEN;
  return call(env, token, `/api/service/tasks/${encodeURIComponent(taskId)}`, { method: 'GET' }, fetchImpl);
}

export async function actOnLexAgentTask(
  taskId: string,
  action: TaskAction,
  env: LexAgentTaskEnv = process.env,
  fetchImpl: typeof fetch = fetch,
  expectedHash?: string
): Promise<LexAgentTaskResult> {
  if (!/^[a-zA-Z0-9_-]{1,120}$/.test(taskId) || !['approve', 'reject', 'pause', 'cancel'].includes(action))
    return { state: 'unavailable', upstreamStatus: null };
  if (action !== 'approve') {
    return call(env, env.LEXAGENT_TASK_APPROVE_TOKEN,
      `/api/service/tasks/${encodeURIComponent(taskId)}/${action}`, { method: 'POST', body: '{}' }, fetchImpl);
  }
  if (!expectedHash || !/^[a-f0-9]{64}$/.test(expectedHash)) return { state: 'unavailable', upstreamStatus: 422 };
  // Fresh single-use approval authorization: mint (approve scope) then
  // present nonce bound to task+content hash. Standing token alone cannot approve.
  const base = validateLexAgentServiceUrl(env.LEXAGENT_SERVICE_URL);
  const token = env.LEXAGENT_TASK_APPROVE_TOKEN?.trim();
  if (!base || !token || !distinctLexAgentTokens(env)) return { state: 'not_configured' };
  try {
    const mint = await fetchImpl(
      new URL(`/api/service/tasks/${encodeURIComponent(taskId)}/approval-authorization`, base).toString(),
      { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: '{}', cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(8000) });
    if (!mint.ok) return { state: 'unavailable', upstreamStatus: mint.status };
    const minted = (await mint.json()) as { approval_authorization?: string; content_hash?: string };
    if (!minted.approval_authorization || minted.content_hash !== expectedHash)
      return { state: 'unavailable', upstreamStatus: 409 };
    return call(env, token, `/api/service/tasks/${encodeURIComponent(taskId)}/approve`,
      { method: 'POST', body: JSON.stringify({
          approval_authorization: minted.approval_authorization,
          expected_content_hash: expectedHash,
        }) }, fetchImpl);
  } catch {
    return { state: 'unavailable', upstreamStatus: null };
  }
}

/** CSRF/origin guard for owner task POSTs (Bearer auth + same-origin when Origin present). */
export function isSameOriginRequest(origin: string | null, host: string | null): boolean {
  if (!origin) return true;
  try { return new URL(origin).host === host; } catch { return false; }
}

export const V5_AUDIT_INSTRUCTION = 'Inspect the approved V5 repository structure, test inventory and static security; report findings without changes.';
export type LexAgentCapabilities = { state: 'ok' | 'not_configured' | 'unavailable'; auditEnabled: boolean; mockDefault: boolean };
export async function fetchLexAgentCapabilities(
  env: LexAgentTaskEnv = process.env,
  fetchImpl: typeof fetch = fetch
): Promise<LexAgentCapabilities> {
  const base = validateLexAgentServiceUrl(env.LEXAGENT_SERVICE_URL);
  const token = env.LEXAGENT_READ_TOKEN?.trim();
  const disabled = { auditEnabled: false, mockDefault: false };
  if (!base || !token || !distinctLexAgentTokens(env)) return { state: 'not_configured', ...disabled };
  try {
    const res = await fetchImpl(new URL('/api/service/task-capabilities', base).toString(), {
      headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(8000)
    });
    if (!res.ok) return { state: 'unavailable', ...disabled };
    const cap = await res.json();
    return { state: 'ok', mockDefault: cap.mock_default === true,
      auditEnabled: cap.mock_default === false && cap.deterministic_cloud_audit_enabled === true &&
        cap.repository === 'ishadarinag3-png/crimimal-law-updation-v5-antigravity' &&
        cap.read_only_audit_instruction === V5_AUDIT_INSTRUCTION &&
        cap.repository_writes_enabled === false && cap.live_model_enabled_for_audit === false };
  } catch { return { state: 'unavailable', ...disabled }; }
}
