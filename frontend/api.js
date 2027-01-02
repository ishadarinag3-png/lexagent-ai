/**
 * LexAgent AI V2 — Backend API Adapter
 * Speaks the exact Python FastAPI contract so this frontend drops directly
 * into ishadarinag3-png/lexagent-ai with zero backend rewrites.
 *
 * Security invariants:
 * - Never stores raw Owner or scoped tokens in localStorage.
 * - Uses HttpOnly, Secure, SameSite cookies (`credentials: 'same-origin'`).
 * - Attaches X-CSRF-Token automatically on mutating requests.
 */

let csrfTokenCache = '';

export function setCsrfToken(token) {
  csrfTokenCache = String(token || '');
}

export function readCookie(name) {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : '';
}

export function esc(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export async function apiRequest(path, opts = {}) {
  const method = String(opts.method || 'GET').toUpperCase();
  const headers = Object.assign({ Accept: 'application/json' }, opts.headers || {});
  if (opts.body !== undefined && !(opts.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrf = readCookie('lex_csrf') || csrfTokenCache;
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }
  const res = await fetch(path, {
    ...opts,
    method,
    headers,
    credentials: 'same-origin',
    cache: 'no-store',
  });
  let data = {};
  try {
    data = await res.json();
  } catch (_) {
    data = {};
  }
  if (!res.ok) {
    const err = new Error(
      (typeof data.detail === 'string' && data.detail) ||
        data.error ||
        `HTTP ${res.status}`
    );
    err.status = res.status;
    err.payload = data;
    throw err;
  }
  return data;
}

export const LexAPI = {
  health: () => apiRequest('/api/health'),
  session: () => apiRequest('/api/auth/session'),
  login: (token, rememberDevice = true, deviceLabel = '') =>
    apiRequest('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        token,
        remember_device: rememberDevice,
        device_label: deviceLabel,
      }),
    }),
  logout: () => apiRequest('/api/auth/logout', { method: 'POST' }),
  rotateSession: () => apiRequest('/api/auth/rotate', { method: 'POST' }),
  listSessions: () => apiRequest('/api/auth/sessions'),
  revokeSession: (id) =>
    apiRequest(`/api/auth/sessions/${encodeURIComponent(id)}/revoke`, { method: 'POST' }),
  logoutAll: () => apiRequest('/api/auth/logout-all', { method: 'POST' }),

  overview: () => apiRequest('/api/overview'),
  agents: () => apiRequest('/api/agents'),
  toggleAgent: (id, enabled) =>
    apiRequest(`/api/agents/${encodeURIComponent(id)}/toggle`, {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),

  askChief: (instruction) =>
    apiRequest('/api/chief/ask', {
      method: 'POST',
      body: JSON.stringify({ instruction }),
    }),
  runAll: () => apiRequest('/api/chief/run-all', { method: 'POST' }),
  resumeRun: (runId) =>
    apiRequest(`/api/chief/runs/${encodeURIComponent(runId)}/resume`, { method: 'POST' }),
  dispatchCloud: (instruction, mode = 'queued') =>
    apiRequest('/api/chief/cloud/dispatch', {
      method: 'POST',
      body: JSON.stringify({ instruction, mode }),
    }),
  cloudRuns: (limit = 16) => apiRequest(`/api/cloud/runs?limit=${limit}`),
  cancelCloudRun: (runId) =>
    apiRequest(`/api/cloud/runs/${encodeURIComponent(runId)}/cancel`, { method: 'POST' }),
  resumeCloudRun: (runId) =>
    apiRequest(`/api/cloud/runs/${encodeURIComponent(runId)}/resume`, { method: 'POST' }),

  attestBudget: (minutesUsed, billingDisabled) =>
    apiRequest('/api/cloud/budget/attest', {
      method: 'POST',
      body: JSON.stringify({ gemini_billing_disabled: billingDisabled, actions_minutes_used_this_month: minutesUsed }),
    }),

  setControl: (mode, reason = '') =>
    apiRequest('/api/control', {
      method: 'POST',
      body: JSON.stringify({ mode, reason }),
    }),

  tasks: (limit = 100) => apiRequest(`/api/tasks?limit=${limit}`),
  events: (limit = 120) => apiRequest(`/api/events?limit=${limit}`),
  approvals: () => apiRequest('/api/approvals'),
  decideApproval: (id, decision, note = '') =>
    apiRequest(`/api/approvals/${encodeURIComponent(id)}/decide`, {
      method: 'POST',
      body: JSON.stringify({ decision, note }),
    }),

  memory: (q = '') => apiRequest(`/api/memory?q=${encodeURIComponent(q)}`),
  register: () => apiRequest('/api/register'),

  repoTree: (relPath = '') => apiRequest(`/api/repo/tree?path=${encodeURIComponent(relPath)}`),
  repoFile: (relPath) => apiRequest(`/api/repo/file?path=${encodeURIComponent(relPath)}`),
  repoDiff: () => apiRequest('/api/repo/diff'),
  securityScan: () => apiRequest('/api/repo/security-scan', { method: 'POST' }),

  judgmentSources: () => apiRequest('/api/judgments/sources'),
  probeSource: (code) =>
    apiRequest(`/api/judgments/sources/${encodeURIComponent(code)}/probe`, { method: 'POST' }),
  judgments: (q = '', includeUnverified = false) =>
    apiRequest(
      `/api/judgments?q=${encodeURIComponent(q)}${includeUnverified ? '&include_unverified=true' : ''}`
    ),
  fetchPdf: (pdfUrl, courtCode = 'SCI') =>
    apiRequest('/api/judgments/fetch', {
      method: 'POST',
      body: JSON.stringify({ pdf_url: pdfUrl, court_code: courtCode }),
    }),
  uploadPdf: (file, courtCode = 'UPLOADED', officialSourceUrl = '') => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('court_code', courtCode);
    if (officialSourceUrl) fd.append('official_source_url', officialSourceUrl);
    return apiRequest('/api/judgments/upload', { method: 'POST', body: fd });
  },
  transitionJudgment: (id, newStatus) =>
    apiRequest(`/api/judgments/${encodeURIComponent(id)}/transition`, {
      method: 'POST',
      body: JSON.stringify({ new_status: newStatus }),
    }),

  schedules: () => apiRequest('/api/schedules'),
  runSchedule: (id) =>
    apiRequest(`/api/schedules/${encodeURIComponent(id)}/run`, { method: 'POST' }),
  integrations: () => apiRequest('/api/integrations'),
  checkIntegrations: () => apiRequest('/api/integrations/check', { method: 'POST' }),
  models: () => apiRequest('/api/models'),
  modelSetup: () => apiRequest('/api/models/setup'),
  saveModelSetup: (payload) =>
    apiRequest('/api/models/setup', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteModelSetup: (provider) =>
    apiRequest(`/api/models/setup/${encodeURIComponent(provider)}`, {
      method: 'DELETE',
    }),
  testModelSetup: (provider) =>
    apiRequest(`/api/models/test/${encodeURIComponent(provider)}`, {
      method: 'POST',
    }),
  persistenceStatus: () => apiRequest('/api/system/persistence-status'),
  controlCentreReadiness: () => apiRequest('/api/control-centre/readiness'),
};

export async function detectRuntimeVersion() {
  try {
    const res = await fetch('/static/version.json', { cache: 'no-store' });
    if (!res.ok) return null;
    return await res.json();
  } catch (_) {
    return null;
  }
}

export function clientSidePiiCheck(text) {
  const s = String(text || '');
  const reasons = [];
  if (/\b\d{4}\s\d{4}\s\d{4}\b/.test(s)) reasons.push('Aadhaar-like number');
  if (/\b[A-Z]{5}\d{4}[A-Z]\b/.test(s)) reasons.push('PAN-like number');
  if (/(?:\+91[\s-]?)?[6-9]\d{9}\b/.test(s)) reasons.push('Mobile number');
  if (/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/.test(s)) reasons.push('Email address');
  if (/\b(vakalatnama|case diary|fir copy|\[confidential\])\b/i.test(s)) {
    reasons.push('Confidential client marker');
  }
  return { blocked: reasons.length > 0, reasons };
}
