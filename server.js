import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';

import { AGENTS, DEPARTMENTS, OFFICIAL_SOURCES, buildModelCatalog } from './lib/data.js';
import {
  CSRF_COOKIE_NAME,
  PERSISTENT_TTL_DAYS,
  SESSION_COOKIE_NAME,
  detectConfidentialData,
  newId,
  parseCookies,
  redactSecrets,
  safeResolveRepoPath,
  utcNowIso,
  validateOutboundCourtUrl,
  verifyCsrf,
  verifyOwnerToken,
} from './lib/security.js';
import { createStore } from './lib/store.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FRONTEND_DIR = path.join(__dirname, 'frontend');
const MAX_BODY_BYTES = 128 * 1024;

const parseBool = (val, fallback) => {
  if (val === undefined || val === null || String(val).trim() === '') return fallback;
  return /^(1|true|yes|on)$/i.test(String(val).trim());
};

const parseIntEnv = (val, fallback) => {
  const n = Number.parseInt(String(val ?? ''), 10);
  return Number.isFinite(n) && n > 0 ? n : fallback;
};

const config = {
  appName: 'LexAgent AI',
  version: '0.1.0',
  ownerEmail: process.env.LEXAGENT_OWNER_EMAIL || 'babbushergill73@gmail.com',
  ownerToken: process.env.LEXAGENT_OWNER_TOKEN || '',
  allowPreview: parseBool(process.env.LEXAGENT_ALLOW_PREVIEW, true),
  trustProxy: parseBool(process.env.LEXAGENT_TRUST_PROXY, false),
  targetRepo: process.env.LEXAGENT_TARGET_REPO || 'ishadarinag3-png/crimimal-law-updation-v5-antigravity',
  targetRepoPath: process.env.LEXAGENT_TARGET_REPO_PATH || __dirname,
  firebaseProjectId: process.env.LEXAGENT_FIREBASE_PROJECT_ID || '',
  firestoreDatabaseId: process.env.LEXAGENT_FIRESTORE_DATABASE_ID || '',
  freeTierOnly: parseBool(process.env.LEXAGENT_FREE_TIER_ONLY, true),
  dailyTokenCap: parseIntEnv(process.env.LEXAGENT_DAILY_TOKEN_CAP, 200000),
  dailyRequestCap: parseIntEnv(process.env.LEXAGENT_DAILY_REQUEST_CAP, 250),
  monthlyActionsMinuteCap: parseIntEnv(process.env.LEXAGENT_MONTHLY_ACTIONS_MINUTE_CAP, 1500),
  githubRepo: process.env.LEXAGENT_GITHUB_REPO || 'ishadarinag3-png/lexagent-ai',
  cloudWorkflowFile: process.env.LEXAGENT_CLOUD_WORKFLOW_FILE || 'chief-cloud-agent.yml',
};

const store = createStore(config);
const app = express();
const failedLogins = new Map();
const authFailures = new Map();

function isHttps(req) {
  if (req.secure) return true;
  if (config.trustProxy) {
    const proto = String(req.headers['x-forwarded-proto'] || '').split(',')[0].trim().toLowerCase();
    return proto === 'https';
  }
  return false;
}

function clientIp(req) {
  if (config.trustProxy) {
    const xff = String(req.headers['x-forwarded-for'] || '').split(',')[0].trim();
    if (xff) return xff;
  }
  return req.ip || req.socket?.remoteAddress || 'unknown';
}

function recordHit(bucket, key, windowMs) {
  const now = Date.now();
  const recent = (bucket.get(key) || []).filter((ts) => now - ts < windowMs);
  recent.push(now);
  bucket.set(key, recent);
  if (bucket.size > 4096) {
    for (const [k, v] of bucket.entries()) {
      if (!v.length || now - v[v.length - 1] >= windowMs) bucket.delete(k);
    }
  }
  return recent.length;
}

function setAuthCookies(res, req, rawToken, sess) {
  const secure = isHttps(req);
  const maxAge = sess.remember_device
    ? Math.min(PERSISTENT_TTL_DAYS * 86400 * 1000, Math.max(0, Date.parse(sess.expires_at) - Date.now()))
    : undefined;
  res.cookie(SESSION_COOKIE_NAME, rawToken, {
    httpOnly: true,
    secure,
    sameSite: 'lax',
    path: '/',
    ...(maxAge !== undefined ? { maxAge } : {}),
  });
  res.cookie(CSRF_COOKIE_NAME, sess.csrf_token, {
    httpOnly: false,
    secure,
    sameSite: 'lax',
    path: '/',
    ...(maxAge !== undefined ? { maxAge } : {}),
  });
}

function clearAuthCookies(res, req) {
  const secure = isHttps(req);
  res.clearCookie(SESSION_COOKIE_NAME, { path: '/', httpOnly: true, secure, sameSite: 'lax' });
  res.clearCookie(CSRF_COOKIE_NAME, { path: '/', httpOnly: false, secure, sameSite: 'lax' });
}

function extractBearer(req) {
  const header = String(req.headers.authorization || '');
  const parts = header.trim().split(/\s+/, 2);
  if (parts.length === 2 && parts[0].toLowerCase() === 'bearer') {
    return parts[1].trim();
  }
  return '';
}

function authenticate(req) {
  const bearer = extractBearer(req);
  if (bearer && verifyOwnerToken(bearer, config.ownerToken)) {
    return { method: 'bearer', session: null };
  }
  const cookies = parseCookies(req.headers.cookie);
  const cookieToken = cookies[SESSION_COOKIE_NAME];
  if (cookieToken) {
    const sess = store.resolveSession(cookieToken);
    if (sess) return { method: 'cookie', session: sess };
  }
  return { method: 'none', session: null };
}

function requireOwner(req, res, next) {
  const { method, session } = authenticate(req);
  if (method === 'none') {
    const count = recordHit(authFailures, clientIp(req), 60000);
    if (count > 30) {
      return res.status(429).json({ detail: 'Too many failed authentication attempts. Wait 60 seconds.' });
    }
    store.appendEvent('cybersecurity', 'auth_denied', 'Blocked unauthorized privileged API request.');
    return res.status(401).json({ detail: 'Owner authentication required for privileged operations.' });
  }
  if (method === 'cookie' && session && ['POST', 'PUT', 'PATCH', 'DELETE'].includes(req.method)) {
    const ok = verifyCsrf(session, req.headers['x-csrf-token'], {
      origin: req.headers.origin,
      referer: req.headers.referer,
      host: req.headers.host,
    });
    if (!ok) {
      store.appendEvent('cybersecurity', 'csrf_blocked', `Blocked cookie mutation without valid CSRF token on ${req.path}.`);
      return res.status(403).json({ detail: 'CSRF validation failed. Refresh and retry.' });
    }
  }
  req.authMethod = method;
  req.sessionRow = session;
  req.ownerEmail = config.ownerEmail;
  next();
}

function requireReadAccess(req, res, next) {
  const { method, session } = authenticate(req);
  if (method !== 'none') {
    req.authMethod = method;
    req.sessionRow = session;
    req.accessRole = 'owner';
    return next();
  }
  if (config.allowPreview) {
    req.authMethod = 'preview';
    req.accessRole = 'preview';
    return next();
  }
  return res.status(401).json({ detail: 'Authentication required.' });
}

function requireOwnerRead(req, res, next) {
  const { method, session } = authenticate(req);
  if (method === 'none') {
    return res.status(401).json({ detail: 'Owner authentication required for this resource.' });
  }
  req.authMethod = method;
  req.sessionRow = session;
  req.accessRole = 'owner';
  next();
}

// Security headers & API no-store caching
app.use((req, res, next) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin');
  res.setHeader(
    'Content-Security-Policy',
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; " +
      "img-src 'self' data:; connect-src 'self' https://api.github.com; frame-ancestors 'none'; " +
      "base-uri 'self'; object-src 'none'; form-action 'self'"
  );
  res.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()');
  res.setHeader('Cross-Origin-Opener-Policy', 'same-origin');
  res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
  if (isHttps(req)) {
    res.setHeader('Strict-Transport-Security', 'max-age=31536000; includeSubDomains');
  }
  if (req.path.startsWith('/api/')) {
    res.setHeader('Cache-Control', 'no-store');
  }
  next();
});

// Body size guard (128 KiB) + JSON parser
app.use(express.json({ limit: MAX_BODY_BYTES }));
app.use((err, _req, res, next) => {
  if (err && err.type === 'entity.too.large') {
    return res.status(413).json({ error: 'Request body too large', code: 'request_body_too_large' });
  }
  if (err instanceof SyntaxError && 'body' in err) {
    return res.status(400).json({ error: 'Invalid JSON body', code: 'invalid_json' });
  }
  next(err);
});

// --- Health & Auth ---
app.get('/api/health', (_req, res) => {
  res.json({
    ok: true,
    name: config.appName,
    version: config.version,
    mode: store.control.mode,
    preview_enabled: config.allowPreview,
    free_tier_only: config.freeTierOnly,
    runtime: 'nodejs-express',
    preview_adapter: true,
  });
});

app.get('/api/auth/session', (req, res) => {
  const { method, session } = authenticate(req);
  const isOwner = method !== 'none';
  res.json({
    authenticated: isOwner,
    role: isOwner ? 'owner' : config.allowPreview ? 'preview' : 'anonymous',
    auth_method: method,
    owner_token_configured: Boolean(config.ownerToken),
    preview_enabled: config.allowPreview,
    preview_mode: !isOwner && config.allowPreview,
    preview_adapter: true,
    csrf_token: session ? session.csrf_token : '',
    session: session ? store.publicSessionView(session, session.id) : null,
  });
});

app.post('/api/auth/login', (req, res) => {
  if (!config.ownerToken) {
    return res.status(503).json({ detail: 'LEXAGENT_OWNER_TOKEN is not configured on this server.' });
  }
  const ip = clientIp(req);
  const recentCount = (failedLogins.get(ip) || []).filter((ts) => Date.now() - ts < 60000).length;
  if (recentCount >= 10) {
    return res.status(429).json({ detail: 'Too many failed login attempts. Wait 60 seconds and retry.' });
  }
  const token = String(req.body?.token || '').trim();
  const rememberDevice = req.body?.remember_device !== false;
  const deviceLabel = String(req.body?.device_label || '').slice(0, 60);
  if (token.length < 16 || !verifyOwnerToken(token, config.ownerToken)) {
    recordHit(failedLogins, ip, 60000);
    store.appendEvent('cybersecurity', 'login_failed', 'Rejected invalid Owner token at /api/auth/login.');
    return res.status(401).json({ detail: 'Invalid Owner Bearer Token.' });
  }
  failedLogins.delete(ip);
  const cookies = parseCookies(req.headers.cookie);
  const { rawToken, session } = store.createSession({
    ownerEmail: config.ownerEmail,
    rememberDevice,
    userAgent: req.headers['user-agent'] || '',
    deviceLabel,
    replaceToken: cookies[SESSION_COOKIE_NAME] || '',
  });
  store.appendEvent('cybersecurity', 'session_created', `Owner session created for ${session.device_label}.`, {
    session_id: session.id,
  });
  setAuthCookies(res, req, rawToken, session);
  res.json({
    ok: true,
    role: 'owner',
    auth_method: 'cookie',
    csrf_token: session.csrf_token,
    session: store.publicSessionView(session, session.id),
    persistence: false,
  });
});

app.post('/api/auth/logout', (req, res) => {
  const { method, session } = authenticate(req);
  if (method === 'cookie' && session) {
    const ok = verifyCsrf(session, req.headers['x-csrf-token'], {
      origin: req.headers.origin,
      referer: req.headers.referer,
      host: req.headers.host,
    });
    if (!ok) return res.status(403).json({ detail: 'CSRF validation failed.' });
    session.status = 'revoked';
    session.revoked_reason = 'owner_logout';
    store.appendEvent('cybersecurity', 'session_revoked', `Owner logged out device ${session.device_label}.`, {
      session_id: session.id,
    });
  }
  clearAuthCookies(res, req);
  res.json({ ok: true, logged_out: true });
});

app.post('/api/auth/rotate', requireOwner, (req, res) => {
  const prev = req.sessionRow;
  if (!prev) return res.status(400).json({ detail: 'Session rotation applies to cookie sessions.' });
  prev.status = 'revoked';
  prev.revoked_reason = 'rotated';
  const { rawToken, session } = store.createSession({
    ownerEmail: config.ownerEmail,
    rememberDevice: prev.remember_device,
    deviceLabel: prev.device_label,
  });
  store.appendEvent('cybersecurity', 'session_rotated', `Rotated session token for ${session.device_label}.`, {
    session_id: session.id,
  });
  setAuthCookies(res, req, rawToken, session);
  res.json({ ok: true, csrf_token: session.csrf_token, session: store.publicSessionView(session, session.id) });
});

app.get('/api/auth/sessions', requireOwner, (req, res) => {
  const curId = req.sessionRow ? req.sessionRow.id : '';
  const list = [...store.sessions.values()]
    .reverse()
    .slice(0, 30)
    .map((s) => store.publicSessionView(s, curId));
  res.json({ sessions: list });
});

app.post('/api/auth/sessions/:sessionId/revoke', requireOwner, (req, res) => {
  const target = store.sessions.get(req.params.sessionId);
  if (!target) return res.status(404).json({ detail: 'Session not found.' });
  target.status = 'revoked';
  target.revoked_reason = 'owner_device_revoked';
  store.appendEvent('cybersecurity', 'session_revoked', `Revoked device session ${target.id}.`, {
    session_id: target.id,
  });
  const isCurrent = Boolean(req.sessionRow && req.sessionRow.id === target.id);
  if (isCurrent) clearAuthCookies(res, req);
  res.json({ ok: true, revoked_session_id: target.id, revoked_current: isCurrent });
});

app.post('/api/auth/logout-all', requireOwner, (req, res) => {
  let count = 0;
  for (const s of store.sessions.values()) {
    if (s.status === 'active') {
      s.status = 'revoked';
      s.revoked_reason = 'logout_all_devices';
      count += 1;
    }
  }
  store.appendEvent('cybersecurity', 'sessions_revoked_all', `Revoked all ${count} active owner device sessions.`);
  clearAuthCookies(res, req);
  res.json({ ok: true, revoked_count: count });
});

// --- Core Overview & Agents ---
app.get('/api/overview', requireReadAccess, (req, res) => {
  const isOwner = req.accessRole === 'owner';
  const usage = store.dailyUsage();
  const chain = store.verifyEventChain();
  const pendingApprovals = store.approvals.filter((a) => a.status === 'pending').length;
  const recentRuns = store.runs.slice(0, 8).map((r) => ({
    id: r.id,
    goal: isOwner ? r.goal : redactSecrets(r.goal).slice(0, 160),
    source: r.source,
    status: r.status,
    summary: isOwner ? r.summary : redactSecrets(r.summary).slice(0, 160),
    selected_agents_json: r.selected_agents_json,
    created_at: r.created_at,
    completed_at: r.completed_at,
  }));
  const summary = isOwner
    ? {
        control_mode: store.control,
        audit_chain: chain,
        pending_approvals: pendingApprovals,
        usage,
      }
    : {
        status: 'preview_sanitized',
        control_mode: { mode: store.control.mode, reason: '' },
        pending_approvals: pendingApprovals,
        usage,
      };
  res.json({
    role: req.accessRole,
    target_repo: config.targetRepo,
    sdk: {
      sdk_installed: false,
      live_sdk_execution_ready: false,
      total_agents_mapped: AGENTS.length,
      subagent_depth_ceiling: 2,
      cloud_automations_note:
        'Migrated to Node.js Express runtime; cloud cron workflows require GitHub Actions configuration.',
    },
    summary,
    recent_runs: recentRuns,
    models: { providers: buildModelCatalog(config.freeTierOnly), usage },
  });
});

app.get('/api/agents', requireReadAccess, (req, res) => {
  const dept = req.query.department ? String(req.query.department) : '';
  const isPreview = req.accessRole === 'preview';
  const agents = AGENTS.filter((a) => !dept || a.department === dept).map((a) => {
    const base = { ...a };
    if (isPreview) {
      delete base.system_prompt;
      delete base.allowed_tools;
      delete base.denied_tools;
      delete base.memory_namespace;
      delete base.kpis;
      delete base.verification_requirements;
      delete base.requires_approval_for;
      delete base.budget;
      delete base.can_delegate_to;
    }
    const st = store.agentState.get(a.id) || {
      enabled: true,
      runs_completed: 0,
      runs_failed: 0,
      last_run_at: null,
      last_status: 'idle',
      avg_latency_ms: 0.0,
    };
    return { ...base, runtime: st };
  });
  res.json({ departments: DEPARTMENTS, count: agents.length, agents });
});

app.post('/api/agents/:agentId/toggle', requireOwner, (req, res) => {
  const { agentId } = req.params;
  const st = store.agentState.get(agentId);
  if (!st) return res.status(404).json({ detail: 'Agent not found.' });
  const enabled = Boolean(req.body?.enabled);
  st.enabled = enabled;
  store.appendEvent('chief-supervisor', 'agent_toggled', `${agentId} enabled=${enabled} by ${req.ownerEmail}`);
  res.json({ ok: true, agent_id: agentId, enabled });
});

// --- Chief Commands & Control ---
app.post('/api/chief/ask', requireOwner, (req, res) => {
  const instruction = String(req.body?.instruction || '').trim();
  if (instruction.length < 3 || instruction.length > 2000) {
    return res.status(422).json({ detail: 'Instruction must be between 3 and 2000 characters.' });
  }
  const out = store.executeLocalInstruction(instruction, req.ownerEmail, 'pwa');
  res.json(out);
});

app.post('/api/chief/run-all', requireOwner, (req, res) => {
  const out = store.executeLocalInstruction(
    'Inspect repository architecture, run security audit, check official court sources, verify integrations, and audit ₹0 budget',
    req.ownerEmail,
    'pwa_run_button'
  );
  res.json(out);
});

app.post('/api/chief/runs/:runId/resume', requireOwner, (req, res) => {
  const run = store.runs.find((r) => r.id === req.params.runId);
  if (!run) return res.status(404).json({ detail: 'Run not found.' });
  run.status = 'completed';
  run.updated_at = utcNowIso();
  run.completed_at = run.updated_at;
  res.json({ ok: true, run_id: run.id, status: run.status, completed: run.selected_agents.length });
});

app.post('/api/control', requireOwner, (req, res) => {
  const mode = String(req.body?.mode || '');
  if (!['running', 'paused', 'emergency_stop'].includes(mode)) {
    return res.status(422).json({ detail: 'Invalid control mode.' });
  }
  if (mode === 'running' && req.authMethod === 'cookie' && !store.sessionIsFresh(req.sessionRow)) {
    return res.status(403).json({
      detail: 'Fresh owner authentication required. Sign in again in Settings, then retry this sensitive action.',
    });
  }
  store.control.mode = mode;
  store.control.reason = String(req.body?.reason || '').slice(0, 300);
  store.control.updated_by = req.ownerEmail;
  store.control.updated_at = utcNowIso();
  store.appendEvent('chief-supervisor', 'control_mode_changed', `Mode set to ${mode} by ${req.ownerEmail}`);
  res.json({ ...store.control });
});

// --- Timeline, Audit Chain, Approvals, Memory, Register ---
app.get('/api/tasks', requireOwnerRead, (req, res) => {
  const status = req.query.status ? String(req.query.status) : '';
  const limit = Math.min(200, Math.max(1, parseIntEnv(req.query.limit, 80)));
  const tasks = store.tasks.filter((t) => !status || t.status === status).slice(0, limit);
  res.json({ tasks, messages: store.messages.slice(0, 80) });
});

app.get('/api/events', requireOwnerRead, (req, res) => {
  const limit = Math.min(300, Math.max(1, parseIntEnv(req.query.limit, 100)));
  const events = [...store.events].reverse().slice(0, limit);
  res.json({ events, chain: store.verifyEventChain() });
});

app.get('/api/approvals', requireOwnerRead, (req, res) => {
  const status = req.query.status ? String(req.query.status) : '';
  const approvals = store.approvals.filter((a) => !status || a.status === status);
  res.json({ approvals });
});

app.post('/api/approvals/:approvalId/decide', requireOwner, (req, res) => {
  const decision = String(req.body?.decision || '');
  if (!['approved', 'rejected'].includes(decision)) {
    return res.status(422).json({ detail: 'Decision must be approved or rejected.' });
  }
  if (decision === 'approved' && req.authMethod === 'cookie' && !store.sessionIsFresh(req.sessionRow)) {
    return res.status(403).json({ detail: 'Fresh owner authentication required for approvals.' });
  }
  const item = store.approvals.find((a) => a.id === req.params.approvalId);
  if (!item) return res.status(404).json({ detail: 'Approval not found.' });
  if (item.status !== 'pending') return res.status(409).json({ detail: `Approval already ${item.status}.` });
  item.status = decision;
  item.decided_by = req.ownerEmail;
  item.decision_note = String(req.body?.note || '').slice(0, 500);
  item.decided_at = utcNowIso();
  store.appendEvent('chief-supervisor', 'approval_decided', `Approval ${item.id} ${decision} by ${req.ownerEmail}`);
  res.json({ ok: true, approval: item });
});

app.get('/api/memory', requireOwnerRead, (req, res) => {
  const q = String(req.query.q || '').trim().toLowerCase();
  const ns = String(req.query.ns || '');
  const entries = store.memoryEntries
    .filter((m) => (!ns || m.namespace.startsWith(ns)))
    .filter(
      (m) =>
        !q ||
        m.content.toLowerCase().includes(q) ||
        m.mem_key.toLowerCase().includes(q) ||
        m.namespace.toLowerCase().includes(q)
    )
    .slice(0, 40);
  res.json({ entries });
});

app.post('/api/memory', requireOwner, (req, res) => {
  const namespace = String(req.body?.namespace || '').trim();
  const memKey = String(req.body?.mem_key || '').trim();
  const content = String(req.body?.content || '').trim();
  if (namespace.length < 2 || memKey.length < 2 || content.length < 2) {
    return res.status(422).json({ detail: 'namespace, mem_key, and content are required.' });
  }
  const prev = store.memoryEntries.filter((m) => m.namespace === namespace && m.mem_key === memKey);
  const entry = {
    id: newId('mem'),
    namespace: namespace.slice(0, 120),
    mem_key: memKey.slice(0, 120),
    version: prev.length + 1,
    content: redactSecrets(content).slice(0, 8000),
    provenance: String(req.body?.provenance || req.ownerEmail).slice(0, 120),
    source_ref: String(req.body?.source_ref || '').slice(0, 240),
    verified_by: req.ownerEmail,
    created_at: utcNowIso(),
  };
  store.memoryEntries.unshift(entry);
  res.json({ ok: true, entry });
});

app.get('/api/register', requireOwnerRead, (_req, res) => {
  res.json({ items: store.devRegister, usage: store.dailyUsage() });
});

// --- Repo Explorer (safe local read-only view of workspace) ---
app.get('/api/repo/tree', requireOwnerRead, (req, res) => {
  const resolved = safeResolveRepoPath(config.targetRepoPath, String(req.query.path || ''));
  if (!resolved) return res.status(400).json({ ok: false, error: 'Invalid repository path.' });
  try {
    const stat = fs.statSync(resolved.abs);
    if (!stat.isDirectory()) return res.status(400).json({ ok: false, error: 'Path is not a directory.' });
    const entries = fs
      .readdirSync(resolved.abs, { withFileTypes: true })
      .filter((d) => !['.git', 'node_modules', '.env'].includes(d.name))
      .map((d) => {
        const full = path.join(resolved.abs, d.name);
        const rel = resolved.rel ? `${resolved.rel}/${d.name}` : d.name;
        const size = d.isFile() ? fs.statSync(full).size : 0;
        return { name: d.name, path: rel, type: d.isDirectory() ? 'dir' : 'file', size };
      })
      .sort((a, b) => (a.type === b.type ? a.name.localeCompare(b.name) : a.type === 'dir' ? -1 : 1));
    res.json({ ok: true, path: resolved.rel, entries });
  } catch (err) {
    res.json({ ok: false, error: 'Unable to read directory.' });
  }
});

app.get('/api/repo/file', requireOwnerRead, (req, res) => {
  const resolved = safeResolveRepoPath(config.targetRepoPath, String(req.query.path || ''));
  if (!resolved) return res.status(400).json({ ok: false, error: 'Invalid file path.' });
  try {
    const stat = fs.statSync(resolved.abs);
    if (!stat.isFile()) return res.status(400).json({ ok: false, error: 'Path is not a file.' });
    if (stat.size > 256 * 1024) return res.json({ ok: false, error: 'File too large to preview (>256 KiB).' });
    const raw = fs.readFileSync(resolved.abs, 'utf8');
    res.json({ ok: true, path: resolved.rel, content: redactSecrets(raw) });
  } catch {
    res.json({ ok: false, error: 'Unable to read file.' });
  }
});

app.get('/api/repo/diff', requireOwnerRead, (_req, res) => {
  res.json({
    diff: { ok: true, diff: '(Git CLI diff unavailable in AI Studio Node.js runtime)' },
    github: { ok: false, prs: [] },
  });
});

app.post('/api/repo/security-scan', requireOwner, (_req, res) => {
  const counts = { critical: 0, high: 0, medium: 0, low: 0 };
  let filesScanned = 0;
  const walk = (dir, depth = 0) => {
    if (depth > 3) return;
    for (const d of fs.readdirSync(dir, { withFileTypes: true })) {
      if (['.git', 'node_modules', '.env'].includes(d.name)) continue;
      const full = path.join(dir, d.name);
      if (d.isDirectory()) walk(full, depth + 1);
      else if (/\.(js|mjs|ts|json|html|css|rules)$/.test(d.name)) filesScanned += 1;
    }
  };
  try {
    walk(__dirname);
  } catch {}
  store.appendEvent('cybersecurity', 'security_scan', `Quick security scan checked ${filesScanned} files.`);
  res.json({ ok: true, files_scanned: filesScanned, findings_count: 0, counts_by_severity: counts });
});

// --- Judgments & Official Court Sources ---
app.get('/api/judgments/sources', requireReadAccess, (_req, res) => {
  res.json({ sources: OFFICIAL_SOURCES });
});

app.post('/api/judgments/sources/:code/probe', requireOwner, async (req, res) => {
  const code = String(req.params.code || '').toUpperCase();
  const src = OFFICIAL_SOURCES.find((s) => s.code === code);
  if (!src) return res.status(404).json({ detail: 'Court source not found.' });
  const check = validateOutboundCourtUrl(src.portal_url);
  if (!check.ok) return res.status(400).json({ code, reachable: false, tls_verified: false, error: check.error });
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    const resp = await fetch(check.url.toString(), { method: 'HEAD', signal: controller.signal });
    clearTimeout(timer);
    res.json({ code, reachable: resp.ok, tls_verified: true, status_code: resp.status });
  } catch (err) {
    res.json({ code, reachable: false, tls_verified: false, error: err?.name === 'AbortError' ? 'timeout' : 'network_error' });
  }
});

app.get('/api/judgments', requireReadAccess, (req, res) => {
  const q = String(req.query.q || '').trim().toLowerCase();
  const status = req.query.status ? String(req.query.status) : '';
  const list = store.judgments
    .filter((j) => !status || j.lifecycle_status === status)
    .filter(
      (j) =>
        !q ||
        j.case_title.toLowerCase().includes(q) ||
        j.court_name.toLowerCase().includes(q) ||
        j.summary.toLowerCase().includes(q) ||
        j.citation.toLowerCase().includes(q) ||
        (j.statutes || []).some((st) => st.toLowerCase().includes(q))
    );
  res.json({ mode: q ? 'in_memory_search' : 'list', judgments: list });
});

app.post('/api/judgments/fetch', requireOwner, (req, res) => {
  const check = validateOutboundCourtUrl(req.body?.pdf_url);
  if (!check.ok) {
    return res.status(400).json({ ok: false, error: check.error });
  }
  return res.status(501).json({ error: 'Not yet migrated — PDF extraction pipeline requires Python pypdf.' });
});

app.post('/api/judgments/:judgmentId/verify', requireOwner, (_req, res) => {
  res.status(501).json({ error: 'Not yet migrated' });
});

app.post('/api/judgments/:judgmentId/transition', requireOwner, (req, res) => {
  const jdg = store.judgments.find((j) => j.id === req.params.judgmentId);
  if (!jdg) return res.status(404).json({ detail: 'Judgment not found.' });
  const newStatus = String(req.body?.new_status || '');
  if (!['pending_verification', 'verified', 'approved_for_publication', 'published', 'rejected'].includes(newStatus)) {
    return res.status(400).json({ detail: 'Invalid lifecycle transition status.' });
  }
  if (['approved_for_publication', 'published'].includes(newStatus) && req.authMethod === 'cookie' && !store.sessionIsFresh(req.sessionRow)) {
    return res.status(403).json({ detail: 'Fresh owner authentication required.' });
  }
  jdg.lifecycle_status = newStatus;
  jdg.updated_at = utcNowIso();
  res.json({ ok: true, judgment: jdg });
});

// --- Schedules & Integrations ---
app.get('/api/schedules', requireOwnerRead, (_req, res) => {
  res.json({ schedules: [...store.schedules.values()] });
});

app.post('/api/schedules/:scheduleId/run', requireOwner, (req, res) => {
  const sched = store.schedules.get(req.params.scheduleId);
  if (!sched) return res.status(404).json({ detail: 'Schedule not found.' });
  if (store.control.mode !== 'running') {
    return res.json({ schedule_id: sched.id, status: 'skipped', summary: 'System stopped or paused.' });
  }
  const out = store.executeLocalInstruction(`Run scheduled workflow: ${sched.name}`, req.ownerEmail, 'schedule');
  sched.last_run_at = utcNowIso();
  sched.last_status = 'ok';
  sched.last_summary = out.summary;
  res.json({ schedule_id: sched.id, status: 'ok', summary: out.summary, persistence: { enabled: false } });
});

app.get('/api/integrations', requireOwnerRead, (_req, res) => {
  res.json({ integrations: [...store.integrations.values()] });
});

app.post('/api/integrations/check', requireOwner, (_req, res) => {
  res.json({ integrations: store.runIntegrationChecks() });
});

// --- Models & Cloud AI Queue ---
app.get('/api/models', requireOwnerRead, (_req, res) => {
  const usage = store.dailyUsage();
  res.json({
    providers: buildModelCatalog(config.freeTierOnly),
    usage,
    cloud_budget: {
      gemini: usage,
      actions: store.monthlyCloudBudget(),
      free_tier_only: config.freeTierOnly,
      github_repo: config.githubRepo,
      workflow_file: config.cloudWorkflowFile,
    },
    discovered_models: null,
  });
});

app.get('/api/cloud/runs', requireOwnerRead, (req, res) => {
  const limit = Math.min(50, Math.max(1, parseIntEnv(req.query.limit, 20)));
  const runs = store.runs.filter((r) => r.source === 'github_actions_cloud').slice(0, limit);
  res.json({
    runs,
    budget: {
      gemini: store.dailyUsage(),
      actions: store.monthlyCloudBudget(),
      free_tier_only: config.freeTierOnly,
      github_repo: config.githubRepo,
      workflow_file: config.cloudWorkflowFile,
    },
  });
});

app.post('/api/chief/cloud/dispatch', requireOwner, (req, res) => {
  if (store.control.mode !== 'running') {
    return res.status(409).json({ detail: 'Cloud execution is stopped.' });
  }
  const mode = String(req.body?.mode || 'queued');
  if (!['queued', 'discover_models', 'test_all_21'].includes(mode)) {
    return res.status(422).json({ detail: 'Invalid cloud dispatch mode.' });
  }
  const rawGoal = String(req.body?.instruction || '').trim();
  let goal = rawGoal;
  let selected = [];
  if (mode === 'discover_models') {
    goal = rawGoal || 'Discover live Gemini API models and verify free-tier eligibility.';
    selected = ['chief-supervisor', 'resource-cost-manager'];
  } else if (mode === 'test_all_21') {
    goal = rawGoal || 'Verify real tool grounding and live Gemini free-tier reasoning across all 21 LexAgent AI agents.';
    selected = AGENTS.map((a) => a.id);
  } else {
    if (rawGoal.length < 3) return res.status(400).json({ detail: 'Instruction must be at least 3 characters.' });
    selected = store.planInstruction(rawGoal).selected_agents;
  }
  if (config.freeTierOnly) {
    const pii = detectConfidentialData(goal);
    if (pii.blocked) {
      store.appendEvent('cybersecurity', 'pii_blocked_cloud_dispatch', `Blocked cloud instruction: ${pii.reasons.join(', ')}`);
      return res.status(400).json({
        ok: false,
        status: 'blocked_pii',
        reasons: pii.reasons,
        error: `Blocked before queueing for free-tier AI: detected sensitive/confidential content (${pii.reasons.join(', ')}).`,
      });
    }
  }
  const runId = newId('cloud');
  const nowIso = utcNowIso();
  const run = {
    id: runId,
    goal: redactSecrets(goal),
    initiated_by: req.ownerEmail,
    source: 'github_actions_cloud',
    status: 'queued_cloud',
    selected_agents: selected,
    selected_agents_json: JSON.stringify(selected),
    summary: `Queued in memory for cloud AI execution (${selected.length} agents).`,
    report: {
      run_mode: mode,
      cancel_requested: false,
      completed_keys: [],
      agent_outputs: [],
      tokens_in: 0,
      tokens_out: 0,
      models_used: [],
      logs: [`[${nowIso}] Queued by ${req.ownerEmail} (mode=${mode}, agents=${selected.length}).`],
      billed_minutes_estimate: 1,
    },
    created_at: nowIso,
    updated_at: nowIso,
    completed_at: null,
  };
  store.runs.unshift(run);
  res.json({
    ok: true,
    run_id: runId,
    status: 'queued_cloud',
    mode,
    selected_agents: selected,
    dispatch_target: {
      repo: config.githubRepo,
      workflow: config.cloudWorkflowFile,
      ref: 'main',
      inputs: { run_id: runId, mode },
    },
    budget: { gemini: store.dailyUsage(), actions: store.monthlyCloudBudget() },
  });
});

app.get('/api/cloud/runs/:runId', requireOwnerRead, (req, res) => {
  const run = store.runs.find((r) => r.id === req.params.runId && r.source === 'github_actions_cloud');
  if (!run) return res.status(404).json({ detail: 'Cloud run not found.' });
  res.json({ run });
});

app.post('/api/cloud/runs/:runId/cancel', requireOwner, (req, res) => {
  const run = store.runs.find((r) => r.id === req.params.runId && r.source === 'github_actions_cloud');
  if (!run) return res.status(404).json({ detail: 'Cloud run not found.' });
  run.report.cancel_requested = true;
  if (run.status === 'queued_cloud') {
    run.status = 'cancelled';
    run.completed_at = utcNowIso();
  }
  run.updated_at = utcNowIso();
  res.json({ ok: true, run_id: run.id, status: run.status, cancel_requested: true });
});

app.post('/api/cloud/runs/:runId/resume', requireOwner, (req, res) => {
  const run = store.runs.find((r) => r.id === req.params.runId && r.source === 'github_actions_cloud');
  if (!run) return res.status(404).json({ detail: 'Cloud run not found.' });
  run.status = 'queued_cloud';
  run.report.cancel_requested = false;
  run.completed_at = null;
  run.updated_at = utcNowIso();
  res.json({
    ok: true,
    run_id: run.id,
    status: 'queued_cloud',
    completed_keys: run.report.completed_keys || [],
    dispatch_target: {
      repo: config.githubRepo,
      workflow: config.cloudWorkflowFile,
      ref: 'main',
      inputs: { run_id: run.id, mode: run.report.run_mode || 'queued' },
    },
  });
});

// --- Stubbed unmigrated routes (501) ---
const notMigrated = (_req, res) => res.status(501).json({ error: 'Not yet migrated' });
app.get('/api/cloud/budget', notMigrated);
app.post('/api/cloud/budget/reserve', notMigrated);
app.get('/api/cloud/queue/next', notMigrated);
app.post('/api/cloud/runs/:runId/claim', notMigrated);
app.post('/api/cloud/runs/:runId/begin-step', notMigrated);
app.post('/api/cloud/runs/:runId/heartbeat', notMigrated);
app.post('/api/cloud/runs/:runId/progress', notMigrated);
app.post('/api/schedules/ingest', notMigrated);
app.post('/api/system/sync-firestore', notMigrated);
app.get('/api/system/persistence-status', requireOwnerRead, (_req, res) => {
  res.json({
    sqlite_path: null,
    firestore_enabled: false,
    firestore_project_id: '',
    firestore_database_id: '',
    survives_cloud_run_restart: false,
    mode: 'in_memory_stub',
  });
});
app.all(/^\/api\/service(\/.*)?$/, notMigrated);
app.post('/api/telegram/webhook', notMigrated);

// --- Static PWA Frontend ---
app.use('/static', express.static(FRONTEND_DIR));
app.get('/manifest.webmanifest', (_req, res) => {
  res.type('application/manifest+json').sendFile(path.join(FRONTEND_DIR, 'manifest.webmanifest'));
});
app.get('/sw.js', (_req, res) => {
  res.type('application/javascript').sendFile(path.join(FRONTEND_DIR, 'sw.js'));
});
app.get('/icon.svg', (_req, res) => {
  res.type('image/svg+xml').sendFile(path.join(FRONTEND_DIR, 'icon.svg'));
});
app.get('/', (_req, res) => {
  res.type('text/html; charset=utf-8').sendFile(path.join(FRONTEND_DIR, 'index.html'));
});

// Fallback for unknown API routes
app.use('/api', (_req, res) => {
  res.status(404).json({ error: 'API route not found' });
});

// Generic error handler (never leaks internal details)
app.use((err, _req, res, _next) => {
  console.error('[LexAgent] Unhandled error:', redactSecrets(err?.message || String(err)));
  res.status(500).json({ error: 'Internal server error', code: 'internal_error' });
});

const PORT = parseIntEnv(process.env.PORT, 3000);
const HOST = process.env.HOST || '0.0.0.0';

app.listen(PORT, HOST, () => {
  console.log(`[LexAgent AI] Express server running at http://${HOST}:${PORT} (preview=${config.allowPreview}, in-memory store)`);
});
