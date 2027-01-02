/**
 * LexAgent AI V2 — Visual Autonomous AI Command Centre (Main Controller)
 * Drop-in ES module frontend for the Python FastAPI backend (ishadarinag3-png/lexagent-ai).
 *
 * Security & Honesty invariants:
 * - Zero raw Owner or scoped tokens in localStorage (HttpOnly cookie + CSRF only).
 * - Zero fabricated metrics, fake animations, or random progress percentages.
 * - Cloud work is queued server-side; no privileged GitHub credential is accepted by the browser.
 * - Preserves clear separation between SAMPLE records and real verified judgments.
 */

import {
  LexAPI,
  setCsrfToken,
  readCookie,
  esc,
  detectRuntimeVersion,
  clientSidePiiCheck,
} from './api.js';
import {
  normalizeAgentStatus,
  withCloudResults,
  computeMissionProgress,
  answerActivityQuestion,
} from './activity.js';
import {
  STATUS_META,
  renderAgentNetwork,
  renderAgentSeal,
  renderVirtualOffice,
  renderMissionWorkflow,
  renderLedgerGauges,
  renderLexBot,
} from './visuals.js';

const APP_VERSION = '2.0.7.1';
const UNSENT_DRAFT_KEY = 'lex_unsent_chief_draft';

function saveUnsentDraft() {
  try {
    const val = String($('chief-input')?.value || '').trim();
    if (!val || clientSidePiiCheck(val).blocked) {
      localStorage.removeItem(UNSENT_DRAFT_KEY);
      return;
    }
    localStorage.setItem(UNSENT_DRAFT_KEY, val.slice(0, 2000));
  } catch (_) {}
}

function restoreUnsentDraft() {
  try {
    const saved = localStorage.getItem(UNSENT_DRAFT_KEY);
    if (!saved) return;
    localStorage.removeItem(UNSENT_DRAFT_KEY);
    const input = $('chief-input');
    if (input && !input.value.trim()) input.value = saved;
  } catch (_) {}
}
// Remove obsolete browser-stored dispatch credentials from earlier versions.
try { sessionStorage.removeItem('lex_gh_dispatch_pat_session'); } catch {}

const state = {
  view: 'home',
  vizMode: 'network',
  networkLayout: window.innerWidth < 640 ? 'seal' : 'map',
  liveMotion: false,
  healthOk: false,
  serverDispatchConfigured: false,
  lang: 'en',
  theme: 'system',
  online: navigator.onLine !== false,
  role: 'preview',
  authMethod: 'none',
  previewAdapter: false,
  ownerTokenConfigured: false,
  controlMode: 'unknown',
  selectedAgentId: '',
  deptFilter: '',
  agentSearch: '',
  currentRepoPath: '',
  agents: [],
  departments: [],
  overview: null,
  runs: [],
  tasks: [],
  messages: [],
  events: [],
  chain: null,
  approvals: [],
  sources: [],
  judgments: [],
  schedules: [],
  registerItems: [],
  memoryEntries: [],
  integrations: [],
  modelsPayload: null,
  modelSetup: null,
  repoDiff: null,
  persistence: null,
  chat: [],
  swRegistration: null,
  swWaiting: null,
  deferredInstallPrompt: null,
  pollTimer: null,
  polling: false,
  toastTimer: null,
  recognition: null,
  listening: false,
};

const QUICK_ACTIONS = [
  {
    key: 'qaFindJudgments',
    sub: 'Official court portals',
    instruction:
      'Discover latest criminal law judgments from Supreme Court of India, Punjab & Haryana High Court, and eCourts.',
    goTab: 'approvals',
  },
  {
    key: 'qaVerifyJudgments',
    sub: 'Hash & authenticity',
    instruction:
      'Verify pending judgments against official court PDFs, %PDF magic bytes, SHA-256 hashes, and citation format.',
    goTab: 'approvals',
  },
  {
    key: 'qaUpdateStudy',
    sub: 'BNSS · BNS · BSA',
    instruction:
      'Prepare draft study updates cross-referencing verified criminal law judgments with BNS, BNSS, and BSA sections.',
  },
  {
    key: 'qaImproveSite',
    sub: 'CLPA v5 repo',
    instruction:
      'Inspect the target Criminal Law Practice Academy repository for mobile UX, accessibility, and SEO improvements on an isolated branch.',
  },
  {
    key: 'qaRepairBugs',
    sub: 'Diagnostics & tests',
    instruction:
      'Run codebase diagnostics, identify reproducible bugs, and propose safe fixes on an isolated branch without touching main.',
  },
  {
    key: 'qaSecurity',
    sub: 'Secrets & OWASP',
    action: 'security-scan',
  },
  {
    key: 'qaPerformance',
    sub: 'Speed & bundle',
    instruction:
      'Audit performance, page load weight, caching headers, and mobile rendering bottlenecks across the portal.',
  },
  {
    key: 'qaDuplicates',
    sub: 'Hashes & records',
    instruction:
      'Check judgment records, statutory notes, and study modules for duplicates by SHA-256 hash and normalized title.',
  },
  {
    key: 'qaDatabase',
    sub: 'SQLite & Firestore',
    instruction:
      'Verify database health, backup readiness, audit hash-chain integrity, and Firestore sync status.',
  },
  {
    key: 'qaReport',
    sub: 'Verified summary',
    action: 'completion-report',
  },
];

// --- Helpers ---
const $ = (id) => document.getElementById(id);

function t(key) {
  const dict = window.LEX_I18N?.[state.lang] || window.LEX_I18N?.en || {};
  return dict[key] || window.LEX_I18N?.en?.[key] || key;
}

function safePrefGet(key, fallback = '') {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function safePrefSet(key, val) {
  try {
    localStorage.setItem(key, val);
  } catch {}
}

function fmtTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 19);
  return d.toLocaleString(state.lang === 'pa' ? 'pa-IN' : state.lang === 'hi' ? 'hi-IN' : 'en-IN', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function showToast(msg) {
  const el = $('toast');
  if (!el) return;
  el.textContent = String(msg || '');
  el.hidden = false;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 3800);
}

function statusChipHtml(st) {
  const meta = STATUS_META[st] || STATUS_META.idle;
  return `<strong style="color:${meta.color};white-space:nowrap;">${esc(meta.glyph)} ${esc(t(meta.labelKey) || meta.fallback)}</strong>`;
}

function applyTheme(mode) {
  const valid = ['light', 'dark', 'reading', 'system'].includes(mode) ? mode : 'system';
  state.theme = valid;
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (valid === 'reading') {
    if (meta) meta.content = 'light';
    document.documentElement.dataset.reading = 'true';
    safePrefSet('lex_color_scheme', 'light');
    safePrefSet('lex_reading', '1');
  } else {
    delete document.documentElement.dataset.reading;
    safePrefSet('lex_reading', '0');
    const scheme = valid === 'system' ? 'light dark' : valid;
    if (meta) meta.content = scheme;
    safePrefSet('lex_color_scheme', valid);
  }
  document.querySelectorAll('.theme-btn').forEach((btn) => {
    const active = btn.dataset.theme === valid;
    btn.classList.toggle('primary', active);
    btn.setAttribute('aria-pressed', String(active));
  });
}

function applyLanguage(lang) {
  const valid = ['en', 'pa', 'hi'].includes(lang) ? lang : 'en';
  state.lang = valid;
  document.documentElement.lang = valid;
  safePrefSet('lex_lang', valid);

  document.querySelectorAll('[data-i18n]').forEach((el) => {
    const key = el.getAttribute('data-i18n');
    if (key) el.textContent = t(key);
  });
  document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
    const key = el.getAttribute('data-i18n-placeholder');
    if (key) el.setAttribute('placeholder', t(key));
  });
  document.querySelectorAll('.q-chip').forEach((btn) => {
    const key = btn.getAttribute('data-q-key');
    if (key) btn.textContent = t(key);
  });
  document.querySelectorAll('.lang-btn').forEach((btn) => {
    const active = btn.dataset.lang === valid;
    btn.classList.toggle('primary', active);
    btn.setAttribute('aria-pressed', String(active));
  });

  renderBanners();
  renderQuickActions();
  renderMissionSummary();
  renderKpis();
  if (state.view === 'live') renderLiveStage();
  if (state.view === 'agents') renderAgentsDirectory();
}

function runViewTransition(fn) {
  const prefersReduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  if (typeof document.startViewTransition === 'function' && !prefersReduced) {
    return document.startViewTransition(fn);
  }
  fn();
  return null;
}

function focusViewHeading(view) {
  const heading = document.querySelector(`#view-${view} h1, #view-${view} h2`);
  if (heading && typeof heading.focus === 'function') {
    heading.focus({ preventScroll: true });
  }
}

function switchView(view, { skipTransition = false } = {}) {
  const valid = ['home', 'live', 'agents', 'approvals', 'settings'].includes(view) ? view : 'home';
  const prev = state.view;
  state.view = valid;
  safePrefSet('lex_last_view', valid);
  if (window.location.hash !== `#${valid}`) {
    window.history.replaceState(null, '', `#${valid}`);
  }

  const applyDom = () => {
    document.querySelectorAll('.view').forEach((sec) => {
      sec.classList.toggle('active', sec.id === `view-${valid}`);
    });
    document.querySelectorAll('.desktop-nav-btn, .bottom-tab, .drawer-nav-btn').forEach((btn) => {
      const target = btn.dataset.view || btn.dataset.drawerView;
      if (target === valid) {
        btn.setAttribute('aria-current', 'page');
      } else {
        btn.removeAttribute('aria-current');
      }
    });

    if (valid === 'live') {
      renderLiveStage();
      renderTimeline();
    } else if (valid === 'agents') {
      renderAgentsDirectory();
    } else if (valid === 'approvals') {
      renderApprovalsPanel();
      renderSourcesAndJudgments();
      renderRepoPanel();
      renderOpsAccordion();
    } else if (valid === 'settings') {
      renderSettingsAuth();
      renderResources();
      renderIntegrations();
      renderPersistence();
    }
  };

  if (skipTransition || prev === valid) {
    applyDom();
  } else {
    const vt = runViewTransition(applyDom);
    if (vt && vt.finished) {
      vt.finished.finally(() => focusViewHeading(valid));
    } else {
      focusViewHeading(valid);
    }
  }
  syncPolling();
  window.scrollTo({ top: 0, behavior: 'auto' });
}

// --- Data Loading ---
async function safeLoad(fn, fallback = null) {
  try {
    return await fn();
  } catch (err) {
    if (err?.status === 401 || err?.status === 403 || err?.status === 501) {
      return fallback;
    }
    return fallback;
  }
}

function annotateAgentStatuses() {
  state.tasks = withCloudResults(state.runs, state.tasks);
  const latest = state.runs[0];
  const missionTasks = latest ? state.tasks.filter(t => t.parent_id === latest.id) : [];
  for (const a of state.agents) {
    a._status = normalizeAgentStatus(a, missionTasks, state.messages, state.online);
  }
}

async function bootstrapData() {
  // Health & session first
  const [health, sess] = await Promise.all([
    safeLoad(() => LexAPI.health(), null),
    safeLoad(() => LexAPI.session(), null),
  ]);

  if (health) {
    state.healthOk = health.ok === true;
    state.serverDispatchConfigured = Boolean(health.server_dispatch_configured);
    state.previewAdapter = Boolean(health.preview_adapter || health.runtime === 'nodejs-express');
    if (health.mode) state.controlMode = health.mode;
  } else {
    state.healthOk = false;
    state.serverDispatchConfigured = false;
  }
  if (!sess) { state.role = 'anonymous'; setCsrfToken(''); }
  if (sess) {
    state.role = sess.role || (sess.authenticated ? 'owner' : 'preview');
    state.authMethod = sess.auth_method || 'none';
    state.ownerTokenConfigured = Boolean(sess.owner_token_configured);
    if (sess.preview_adapter) state.previewAdapter = true;
    if (sess.csrf_token) setCsrfToken(sess.csrf_token);
  }

  // Public/read-access payloads
  const [overview, agentsRes, sourcesRes, jdgRes] = await Promise.all([
    safeLoad(() => LexAPI.overview(), null),
    safeLoad(() => LexAPI.agents(), { agents: [], departments: [] }),
    safeLoad(() => LexAPI.judgmentSources(), { sources: [] }),
    safeLoad(() => LexAPI.judgments(''), { judgments: [] }),
  ]);

  state.overview = overview;
  if (overview?.summary?.control_mode?.mode) {
    state.controlMode = overview.summary.control_mode.mode;
  }
  state.runs = overview?.recent_runs || [];
  state.agents = agentsRes?.agents || [];
  state.departments = agentsRes?.departments || [];
  state.sources = sourcesRes?.sources || [];
  state.judgments = jdgRes?.judgments || [];

  // Owner-only payloads
  if (state.role === 'owner') {
    await refreshOwnerData();
  } else {
    state.tasks = [];
    state.messages = [];
    state.events = [];
    state.chain = null;
    state.approvals = [];
    state.schedules = [];
    state.registerItems = [];
    state.memoryEntries = [];
    state.integrations = [];
    state.modelsPayload = overview?.models || null;
    state.modelSetup = null;
    state.repoDiff = null;
    state.persistence = null;
  }

  annotateAgentStatuses();
  populateFilterSelects();
  renderAll();
}

async function refreshOwnerData() {
  const [tasksRes, eventsRes, appRes, schedRes, regRes, memRes, intRes, modRes, setupRes, diffRes, persRes] =
    await Promise.all([
      safeLoad(() => LexAPI.tasks(100), { tasks: [], messages: [] }),
      safeLoad(() => LexAPI.events(120), { events: [], chain: null }),
      safeLoad(() => LexAPI.approvals(), { approvals: [] }),
      safeLoad(() => LexAPI.schedules(), { schedules: [] }),
      safeLoad(() => LexAPI.register(), { items: [] }),
      safeLoad(() => LexAPI.memory(''), { entries: [] }),
      safeLoad(() => LexAPI.integrations(), { integrations: [] }),
      safeLoad(() => LexAPI.models(), null),
      safeLoad(() => LexAPI.modelSetup(), null),
      safeLoad(() => LexAPI.repoDiff(), null),
      safeLoad(() => LexAPI.persistenceStatus(), null),
    ]);

  await refreshCloudRuns();
  state.tasks = tasksRes?.tasks || [];
  state.messages = tasksRes?.messages || [];
  state.events = eventsRes?.events || [];
  state.chain = eventsRes?.chain || null;
  state.approvals = appRes?.approvals || [];
  state.schedules = schedRes?.schedules || [];
  state.registerItems = regRes?.items || [];
  state.memoryEntries = memRes?.entries || [];
  state.integrations = intRes?.integrations || [];
  state.modelsPayload = modRes || state.overview?.models || null;
  state.modelSetup = setupRes;
  state.repoDiff = diffRes;
  state.persistence = persRes;
}

async function refreshCloudRuns() {
  const cloud = await safeLoad(() => LexAPI.cloudRuns(), null);
  if (!cloud?.runs) return;
  const merged = new Map(state.runs.map(r => [r.id, r]));
  for (const r of cloud.runs) merged.set(r.id, r);
  state.runs = [...merged.values()].sort((a,b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
}

async function refreshLiveState() {
  if (state.polling) return;
  state.polling = true;
  try {
  const sess = await safeLoad(() => LexAPI.session(), null);
  if (!sess || sess.role !== state.role) {
    state.role = sess?.role || 'anonymous';
    state.chat = [];
    setCsrfToken(sess?.csrf_token || '');
    await bootstrapData();
    return;
  }
  setCsrfToken(sess.csrf_token || '');
  const [health, overview, agentsRes] = await Promise.all([
    safeLoad(() => LexAPI.health(), null),
    safeLoad(() => LexAPI.overview(), state.overview),
    safeLoad(() => LexAPI.agents(), null),
  ]);
  if (health) {
    state.healthOk = health.ok === true;
    state.serverDispatchConfigured = Boolean(health.server_dispatch_configured);
    if (health.mode) state.controlMode = health.mode;
  } else {
    state.healthOk = false;
  }
  if (overview) {
    state.overview = overview;
    state.runs = overview.recent_runs || [];
    if (overview.summary?.control_mode?.mode) {
      state.controlMode = overview.summary.control_mode.mode;
    }
  }
  if (agentsRes?.agents) {
    state.agents = agentsRes.agents;
  }
  if (state.role === 'owner') {
    await refreshCloudRuns();
    const [tasksRes, eventsRes, appRes] = await Promise.all([
      safeLoad(() => LexAPI.tasks(100), null),
      safeLoad(() => LexAPI.events(120), null),
      safeLoad(() => LexAPI.approvals(), null),
    ]);
    if (tasksRes) {
      state.tasks = tasksRes.tasks || [];
      state.messages = tasksRes.messages || [];
    }
    if (eventsRes) {
      state.events = eventsRes.events || [];
      state.chain = eventsRes.chain || null;
    }
    if (appRes) {
      state.approvals = appRes.approvals || [];
    }
  }
  annotateAgentStatuses();
  renderBanners();
  renderMissionSummary();
  renderKpis();
  if (state.view === 'live') {
    renderLiveStage();
    renderTimeline();
  }
  syncPolling();
  } finally { state.polling = false; }
}

function syncPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  if (['home', 'live'].includes(state.view) && state.role === 'owner' && !document.hidden && state.online) {
    state.pollTimer = setInterval(refreshLiveState, 12000);
  }
}

// --- Rendering ---
function renderAll() {
  renderBanners();
  renderChat();
  renderMissionSummary();
  renderKpis();
  renderQuickActions();
  renderLiveStage();
  renderTimeline();
  renderAgentsDirectory();
  renderApprovalsPanel();
  renderSourcesAndJudgments();
  renderRepoPanel();
  renderOpsAccordion();
  renderSettingsAuth();
  renderResources();
  renderModelSetup();
  renderIntegrations();
  renderPersistence();
}

function computeSystemBeacon() {
  const onlineOk = state.online && state.healthOk;
  const controlOk = state.controlMode === 'running';

  const providers = Array.isArray(state.modelsPayload?.providers)
    ? state.modelsPayload.providers
    : [];
  const readyFreeModels = providers.filter(
    (p) =>
      p.configured === true &&
      p.status === 'ready' &&
      p.tier !== 'paid_blocked' &&
      p.tier !== 'paid' &&
      p.tier !== 'unverified' &&
      Number(p.cost_per_1k_inr || 0) === 0
  );
  const llmConnected = readyFreeModels.length > 0 || state.serverDispatchConfigured;
  const llmDetail = readyFreeModels.length > 0
    ? `Ready: ${readyFreeModels.map((p) => p.model || p.name || p.id).slice(0, 2).join(', ')}`
    : state.serverDispatchConfigured
      ? 'Server cloud LLM dispatch is configured.'
      : 'No free-tier LLM key or server cloud dispatch configured yet.';

  const usage =
    state.modelsPayload?.cloud_budget?.gemini ||
    state.overview?.summary?.usage ||
    state.modelsPayload?.usage ||
    {};
  const freeGuardOn = usage.free_tier_only === true || state.overview?.summary?.free_tier_only === true;
  const tokUsed = Number.isFinite(usage.total_tokens) ? usage.total_tokens : null;
  const tokCap = Number.isFinite(usage.daily_token_cap) ? usage.daily_token_cap : null;
  const reqUsed = Number.isFinite(usage.calls) ? usage.calls : null;
  const reqCap = Number.isFinite(usage.daily_request_cap) ? usage.daily_request_cap : null;
  const quotaExhausted =
    (tokUsed !== null && tokCap !== null && tokCap > 0 && tokUsed >= tokCap) ||
    (reqUsed !== null && reqCap !== null && reqCap > 0 && reqUsed >= reqCap);
  const quotaOk = !quotaExhausted && (state.role !== 'owner' || freeGuardOn || tokCap === null);
  const quotaDetail = quotaExhausted
    ? 'Daily free-tier quota exhausted — paused to preserve ₹0.'
    : tokUsed !== null && tokCap !== null
      ? `${tokUsed.toLocaleString()} / ${tokCap.toLocaleString()} tokens used (₹0 guard)`
      : freeGuardOn
        ? '₹0 free-tier guard active.'
        : state.role === 'owner'
          ? 'Quota status not yet verified.'
          : 'Sign in as Owner to inspect live quota usage.';

  const latest = state.runs[0] || null;
  const missionTasks = latest ? state.tasks.filter((tk) => tk.parent_id === latest.id) : [];
  const hasFailed =
    ['failed', 'blocked'].includes(latest?.status) ||
    missionTasks.some((tk) => ['failed', 'blocked'].includes(tk.status));
  const missionActive = ['running', 'running_cloud', 'queued', 'queued_cloud'].includes(latest?.status);
  const activeMissionIssue = missionActive && hasFailed;
  const missionOk = !hasFailed;
  const missionDetail = hasFailed
    ? `${missionActive ? 'Active' : 'Past'} mission (${latest?.id || 'run'}) has a failed or blocked step.`
    : latest
      ? `Latest mission status: ${latest.status}`
      : 'No active mission errors recorded.';

  const checks = [
    {
      ok: onlineOk,
      label: 'Internet & Server',
      detail: !state.online
        ? 'Device appears offline.'
        : state.healthOk
          ? 'Connected & /api/health returned ok.'
          : 'Server health check failed or unreachable.',
    },
    {
      ok: controlOk,
      label: 'System Control Mode',
      detail:
        state.controlMode === 'running'
          ? 'Running — agents permitted to accept tasks.'
          : `Mode is "${state.controlMode}". Execution halted until resumed.`,
    },
    {
      ok: llmConnected,
      label: 'LLM Connection',
      detail: llmDetail,
    },
    {
      ok: quotaOk,
      label: 'Free-Tier ₹0 Guard',
      detail: quotaDetail,
    },
    {
      ok: missionOk,
      label: 'Recent Mission Health',
      detail: missionDetail,
    },
  ];

  // Top beacon reflects live readiness (Internet + Control Mode + LLM + ₹0 Guard + active mission errors).
  // Historical past failed/blocked missions remain visibly flagged inside the side-panel card below.
  const readyGreen = onlineOk && controlOk && llmConnected && quotaOk && !activeMissionIssue;
  let shortLabel = 'Ready';
  let headline = 'Ready & Connected to LLM';
  let summary = hasFailed
    ? `Live & LLM ready — note: past mission (${latest?.id || 'run'}) had failed or blocked steps.`
    : 'Online, running, within ₹0 limits, and connected to an eligible LLM.';
  if (!readyGreen) {
    if (!state.online || !state.healthOk) {
      shortLabel = 'Offline';
      headline = 'Connection Problem';
      summary = 'Cannot verify live connection to the LexAgent server.';
    } else if (state.controlMode === 'emergency_stop') {
      shortLabel = 'Stopped';
      headline = 'Emergency Stop Active';
      summary = 'All agent work is halted until Owner resumes.';
    } else if (state.controlMode === 'paused') {
      shortLabel = 'Paused';
      headline = 'System Paused';
      summary = 'Resume when you want agents to continue.';
    } else if (quotaExhausted) {
      shortLabel = 'Quota Full';
      headline = 'Free Quota Reached';
      summary = 'Paused automatically to keep ₹0 expenditure.';
    } else if (!llmConnected) {
      shortLabel = 'No LLM';
      headline = 'LLM Not Connected Yet';
      summary = 'Server is online, but no free-tier LLM provider or cloud dispatch is connected yet.';
    } else {
      shortLabel = 'Issue';
      headline = 'Attention Needed';
      summary = 'An active mission has a failed or blocked step.';
    }
  }
  return {
    tone: readyGreen ? 'green' : 'red',
    shortLabel,
    headline,
    summary,
    checks,
  };
}

function renderBeaconAndDrawer() {
  const b = computeSystemBeacon();
  const btn = $('llm-beacon');
  if (btn) {
    btn.classList.remove('tone-red', 'tone-green');
    btn.classList.add(b.tone === 'green' ? 'tone-green' : 'tone-red');
    btn.setAttribute(
      'aria-label',
      `${b.tone === 'green' ? 'Green' : 'Red'} status indicator: ${b.headline}. ${b.summary} Tap to open side panel details.`
    );
    const lbl = btn.querySelector('.beacon-label');
    if (lbl) lbl.textContent = b.shortLabel;
  }

  const card = $('drawer-diag-card');
  const led = $('drawer-diag-led');
  const title = $('drawer-diag-title');
  const sub = $('drawer-diag-sub');
  const list = $('drawer-diag-list');
  const verLine = $('drawer-version-line');
  if (card) {
    card.classList.remove('tone-red', 'tone-green');
    card.classList.add(b.tone === 'green' ? 'tone-green' : 'tone-red');
  }
  if (led) {
    led.classList.remove('tone-red', 'tone-green');
    led.classList.add(b.tone === 'green' ? 'tone-green' : 'tone-red');
  }
  if (title) title.textContent = b.headline;
  if (sub) sub.textContent = b.summary;
  if (list) {
    list.innerHTML = b.checks
      .map(
        (c) => `
        <div class="diag-row">
          <span class="diag-glyph ${c.ok ? 'ok' : 'bad'}" aria-hidden="true">${c.ok ? '✓' : '!'}</span>
          <span><strong>${esc(c.label)}:</strong> ${esc(c.detail)}</span>
        </div>`
      )
      .join('');
  }
  if (verLine) {
    verLine.textContent = `v${APP_VERSION} · ${state.role === 'owner' ? 'Owner signed in' : 'Preview mode'} · Strict ₹0 Guard`;
  }
}

function renderBanners() {
  const topBtn = $('topbar-auth-btn');
  if (topBtn) {
    if (!state.online) {
      topBtn.textContent = t('disconnectedBadge');
      topBtn.classList.remove('owner');
    } else if (state.role === 'owner') {
      topBtn.textContent = t('ownerBadge');
      topBtn.classList.add('owner');
    } else {
      topBtn.textContent = t('previewBadge');
      topBtn.classList.remove('owner');
    }
  }

  const off = $('offline-banner');
  if (off) {
    off.hidden = state.online;
    if (!state.online) off.textContent = t('offlineBanner');
  }

  const mode = $('mode-banner');
  if (mode) {
    const msgs = [];
    if (state.role !== 'owner') msgs.push(t('previewNotice'));
    if (state.previewAdapter) msgs.push(t('previewAdapterNotice'));
    if (state.controlMode !== 'running') {
      msgs.push(state.controlMode === 'unknown' ? 'Execution status unavailable; check connection.' : `System control mode: ${state.controlMode.toUpperCase()}. Execution halted until Owner resumes.`);
    }
    mode.hidden = msgs.length === 0;
    mode.className = `notice-strip ${state.controlMode !== 'running' ? 'error' : ''}`;
    mode.textContent = msgs.join(' · ');
  }

  renderBeaconAndDrawer();
}

function renderChat() {
  const log = $('chat-log');
  if (!log) return;

  const pendingApprovals = state.approvals.filter((a) => a.status === 'pending').length;
  const approvalNote =
    state.role === 'owner' && pendingApprovals > 0
      ? `<div class="chat-msg chief"><strong>Action needed:</strong> ${pendingApprovals} item(s) waiting for your decision in the <strong>Approvals</strong> tab.</div>`
      : '';

  if (!state.chat.length) {
    const historyHtml = state.runs
      .slice(0, 4)
      .reverse()
      .map(
        (r) =>
          `<div class="chat-msg user">${esc(r.goal || 'Mission')}</div>` +
          `<div class="chat-msg chief">${esc(r.summary || `Status: ${r.status}`)}\n<span class="meta-inline tabular">${esc(r.id)} · ${esc(r.status)} · ${esc(fmtTime(r.created_at))}</span></div>`
      )
      .join('');
    log.innerHTML =
      historyHtml ||
      `<div class="chat-msg chief">Chief Supervisory Agent ready. Give an instruction in English, Punjabi (Gurmukhi), or Hindi. Privileged execution requires Owner sign-in in Settings.</div>` +
        approvalNote;
    if (historyHtml && approvalNote) log.innerHTML += approvalNote;
    log.scrollTop = log.scrollHeight;
    return;
  }

  log.innerHTML =
    state.chat
      .map(
        (m) =>
          `<div class="chat-msg ${m.sender === 'user' ? 'user' : 'chief'}">${esc(m.text)}</div>`
      )
      .join('') + approvalNote;
  log.scrollTop = log.scrollHeight;
}

function computeLexBotState() {
  if (state.controlMode === 'emergency_stop') {
    return {
      mood: 'alert',
      label: 'Stopped',
      detail: 'Emergency stop is active — all agent execution is halted until you resume as Owner.',
    };
  }
  if (!state.online) {
    return {
      mood: 'alert',
      label: 'Offline',
      detail: 'Offline — showing the last cached state without live polling.',
    };
  }
  if (state.controlMode === 'paused') {
    return {
      mood: 'waiting',
      label: 'Paused',
      detail: 'System paused by Owner. Tap Resume when ready to continue.',
    };
  }
  const latest = state.runs[0] || null;
  const missionTasks = latest ? state.tasks.filter((tk) => tk.parent_id === latest.id) : [];
  const hasFailed =
    ['failed', 'blocked'].includes(latest?.status) ||
    missionTasks.some((tk) => ['failed', 'blocked'].includes(tk.status));
  if (hasFailed) {
    return {
      mood: 'alert',
      label: 'Needs review',
      detail: 'The latest mission recorded a failed or blocked step requiring review.',
    };
  }
  const recentMsgs = state.messages.filter((m) => {
    const age = Date.now() - Date.parse(m.created_at);
    return Number.isFinite(age) && age >= 0 && age < 120000;
  });
  if (recentMsgs.length > 0 && state.role === 'owner') {
    return {
      mood: 'communicating',
      label: 'Handoff',
      detail: `${recentMsgs.length} recent agent message(s) recorded in the last 2 minutes.`,
    };
  }
  const workingCount = state.agents.filter((a) => a._status === 'working').length;
  if (
    workingCount > 0 ||
    ['running', 'running_cloud'].includes(latest?.status)
  ) {
    return {
      mood: 'working',
      label: 'Working',
      detail: `${workingCount || 1} agent(s) executing recorded tasks.`,
    };
  }
  const pendingApp =
    state.role === 'owner'
      ? state.approvals.filter((a) => a.status === 'pending').length
      : state.overview?.summary?.pending_approvals ?? 0;
  if (pendingApp > 0) {
    return {
      mood: 'waiting',
      label: 'Awaiting OK',
      detail: `${pendingApp} item(s) waiting for Owner decision in Approvals.`,
    };
  }
  if (latest && ['completed', 'succeeded'].includes(latest.status)) {
    return {
      mood: 'completed',
      label: 'Completed',
      detail: `Latest mission (${latest.id}) finished cleanly.`,
    };
  }
  return {
    mood: 'idle',
    label: state.role === 'owner' ? 'Ready' : 'Preview',
    detail:
      state.role === 'owner'
        ? `${state.agents.length || 21} agents standing by (${state.controlMode}).`
        : `Read-only preview (${state.agents.length || 21} agents registered). Sign in for live state.`,
  };
}

function renderMissionSummary() {
  const body = $('mission-summary-body');
  const srcLabel = $('mission-source-label');
  const dock = $('lexbot-dock');
  const bot = computeLexBotState();
  if (dock) {
    dock.innerHTML = renderLexBot(bot.mood, bot.label, `LexBot — ${bot.label}: ${bot.detail}`);
    dock.setAttribute('aria-label', `LexBot: ${bot.label}. ${bot.detail} Tap to explain.`);
    dock.dataset.mood = bot.mood;
  }
  if (!body) return;

  const latest = state.runs[0] || null;
  const p = computeMissionProgress(latest, state.tasks, state.approvals);

  if (srcLabel) {
    if (!state.online) srcLabel.textContent = 'Offline · cached';
    else if (state.role !== 'owner') srcLabel.textContent = 'Read-only preview';
    else if (latest?.status === 'running' || latest?.status === 'running_cloud') {
      srcLabel.textContent = 'Live active';
    } else srcLabel.textContent = 'Recorded state';
  }

  if (!p.hasMission) {
    body.innerHTML = `
      <div class="empty-state">
        ${esc(p.nextAction)}
        <div class="meta-inline" style="margin-top:0.35rem;">System mode: <strong>${esc(state.controlMode)}</strong> · Pending approvals: ${p.approvalsPending}</div>
      </div>`;
    return;
  }

  const pctBlock =
    p.percent !== null
      ? `<div class="progress-track" role="progressbar" aria-valuenow="${p.percent}" aria-valuemin="0" aria-valuemax="100">
           <div class="progress-fill" style="transform:scaleX(${p.percent / 100});"></div>
         </div>
         <div class="meta-inline tabular">${p.completed}/${p.total} recorded tasks completed (${p.percent}%) · ${p.running} running · ${p.pending} pending · ${p.failed + p.blocked} failed/blocked</div>`
      : `<div class="meta-inline">Status: <strong>${esc(p.missionStatus)}</strong> (task count not yet available in this session)</div>`;

  const blockersHtml = p.blockers.length
    ? `<p class="row-body" style="color:var(--st-failed);margin-top:0.45rem;">Blocker: ${esc(p.blockers[0])}</p>`
    : '';

  const canResume =
    state.role === 'owner' && ['paused', 'failed', 'cancelled'].includes(p.missionStatus);

  body.innerHTML = `
    <div class="row-top" style="margin-bottom:0.3rem;">
      <span class="row-title">${esc(p.objective || 'Mission')}</span>
      <span class="meta-inline tabular">${esc(p.missionStatus)}</span>
    </div>
    ${pctBlock}
    ${blockersHtml}
    <p class="row-body" style="margin-top:0.45rem;">Next: ${esc(p.nextAction)}</p>
    <div class="meta-inline" style="margin-top:0.35rem;">Source: ${esc(p.source)} · ${esc(fmtTime(p.createdAt))}</div>
    ${canResume ? `<div class="btn-row" style="margin-top:0.65rem;"><button type="button" class="btn sm secondary" id="btn-resume-latest">${esc(t('resumeMission'))}</button></div>` : ''}
  `;

  const resumeBtn = $('btn-resume-latest');
  if (resumeBtn) {
    resumeBtn.addEventListener('click', () => handleResumeMission(p.id, p.source));
  }
}

function renderKpis() {
  const el = $('kpi-strip');
  const gaugesEl = $('ledger-gauges');
  const usage = state.modelsPayload?.cloud_budget?.gemini || state.overview?.summary?.usage || state.modelsPayload?.usage || {};
  if (gaugesEl) {
    gaugesEl.innerHTML = renderLedgerGauges({
      cloudBudget: state.modelsPayload?.cloud_budget || null,
      usage,
      judgments: state.judgments,
      auditChain: state.chain,
      isOwner: state.role === 'owner',
    });
  }
  if (!el) return;
  const working = state.agents.filter((a) => a._status === 'working').length;
  const pendingApp =
    state.role === 'owner'
      ? state.approvals.filter((a) => a.status === 'pending').length
      : state.overview?.summary?.pending_approvals ?? 0;
  const realVerified = state.judgments.filter(
    (j) =>
      !j.is_sample &&
      ['verified', 'approved_for_publication', 'published'].includes(j.lifecycle_status)
  ).length;
  const sampleCount = state.judgments.filter((j) => j.is_sample).length;
  const tokensUsed = usage.total_tokens;
  const tokenCap = usage.daily_token_cap;

  el.innerHTML = `
    <div class="kpi-cell">
      <div class="kpi-label">Active Team</div>
      <div class="kpi-value tabular">${state.agents.length || "Unavailable"}</div>
      <div class="kpi-note">${working} working now · ${esc(state.controlMode)}</div>
    </div>
    <div class="kpi-cell">
      <div class="kpi-label">Pending Approvals</div>
      <div class="kpi-value tabular">${pendingApp}</div>
      <div class="kpi-note">${state.role === 'owner' ? 'Ready for review' : 'Owner login to decide'}</div>
    </div>
    <div class="kpi-cell">
      <div class="kpi-label">Verified Judgments</div>
      <div class="kpi-value tabular">${realVerified}</div>
      <div class="kpi-note">${sampleCount} SAMPLE study record(s) separate</div>
    </div>
    <div class="kpi-cell">
      <div class="kpi-label">₹0 Free-Tier Guard</div>
      <div class="kpi-value tabular">${usage.free_tier_only === true ? "On" : "Unverified"}</div>
      <div class="kpi-note tabular">${Number.isFinite(tokensUsed) && Number.isFinite(tokenCap) ? `${tokensUsed.toLocaleString()} / ${tokenCap.toLocaleString()} tokens` : "Usage unavailable"}</div>
    </div>
  `;
}

function renderQuickActions() {
  const grid = $('quick-actions-grid');
  if (!grid) return;
  grid.innerHTML = QUICK_ACTIONS.map(
    (qa, idx) => `
      <button type="button" class="quick-tile" data-qa-idx="${idx}">
        <span>${esc(t(qa.key))}</span>
        <small>${esc(qa.sub)}</small>
      </button>`
  ).join('');
  grid.querySelectorAll('.quick-tile').forEach((btn) => {
    btn.addEventListener('click', () => {
      const qa = QUICK_ACTIONS[Number(btn.dataset.qaIdx)];
      if (qa) handleQuickAction(qa);
    });
  });
}

function bindAgentCardTriggers(container) {
  if (!container) return;
  container.querySelectorAll('[data-agent-id]').forEach((el) => {
    const id = el.getAttribute('data-agent-id');
    el.addEventListener('click', () => openAgentDialog(id));
    if (el.tagName.toLowerCase() === 'g') {
      el.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          openAgentDialog(id);
        }
      });
    }
  });
}

function syncMotionUi() {
  const btn = $('btn-toggle-motion');
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const active = state.liveMotion && !reduced;
  document.documentElement.classList.toggle('motion-live', active);
  if (btn) {
    btn.textContent = state.liveMotion ? 'Pause Motion' : 'Live Motion';
    btn.classList.toggle('primary', active);
  }
}

function renderLiveStage() {
  const stage = $('viz-stage');
  const prov = $('viz-provenance');
  const layoutBtn = $('btn-network-layout');
  syncMotionUi();
  if (layoutBtn) {
    layoutBtn.hidden = state.vizMode !== 'network';
    layoutBtn.textContent = state.networkLayout === 'seal' ? 'Map' : 'Seal';
  }
  if (!stage) return;

  document.querySelectorAll('.viz-mode-btn').forEach((btn) => {
    const sel = btn.dataset.mode === state.vizMode;
    btn.setAttribute('aria-selected', String(sel));
  });

  if (prov) {
    if (!state.online) {
      prov.textContent = 'Offline — displaying last cached state without live polling.';
    } else if (state.role !== 'owner') {
      prov.textContent =
        'Read-only preview — showing structural 21-agent network and court pipelines. Sign in as Owner to inspect private task messages.';
    } else if (state.liveMotion) {
      prov.textContent =
        'Live motion active — animations correspond strictly to genuine backend task and communication records. Tap Pause Motion anytime.';
    } else {
      prov.textContent =
        'Static calm mode — lines reflect genuine backend task and communication records. Tap Live Motion to animate active handoffs.';
    }
  }

  if (state.vizMode === 'network') {
    stage.innerHTML =
      state.networkLayout === 'seal'
        ? renderAgentSeal(state.agents, state.messages, state.selectedAgentId, t)
        : renderAgentNetwork(state.agents, state.messages, state.selectedAgentId, t, {
            liveMotion: state.liveMotion,
          });
  } else if (state.vizMode === 'office') {
    stage.innerHTML = renderVirtualOffice(state.agents, state.messages, state.selectedAgentId, t);
  } else {
    stage.innerHTML = renderMissionWorkflow(
      state.runs[0] || null,
      state.tasks,
      state.approvals,
      state.judgments,
      state.sources,
      state.repoDiff
    );
  }
  bindAgentCardTriggers(stage);
}

function populateFilterSelects() {
  const deptSel = $('tl-filter-dept');
  if (deptSel) {
    const cur = deptSel.value;
    deptSel.innerHTML =
      `<option value="">All departments</option>` +
      state.departments.map((d) => `<option value="${esc(d)}">${esc(d)}</option>`).join('');
    deptSel.value = cur;
  }
  const agentSel = $('tl-filter-agent');
  if (agentSel) {
    const cur = agentSel.value;
    agentSel.innerHTML =
      `<option value="">All agents</option>` +
      state.agents.map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join('');
    agentSel.value = cur;
  }
  const deptBar = $('dept-filter-bar');
  if (deptBar) {
    const opts = [''].concat(state.departments);
    deptBar.innerHTML = opts
      .map((d) => {
        const label = d ? d.replace('Infrastructure and Security', 'Infra & Security') : t('allDepartments');
        const active = state.deptFilter === d;
        return `<button type="button" class="seg-btn" role="tab" aria-selected="${active}" data-dept="${esc(d)}">${esc(label)}</button>`;
      })
      .join('');
    deptBar.querySelectorAll('.seg-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.deptFilter = btn.dataset.dept || '';
        populateFilterSelects();
        renderAgentsDirectory();
      });
    });
  }
}

function renderTimeline() {
  const list = $('timeline-list');
  const chainEl = $('chain-status');
  if (!list) return;

  if (chainEl) {
    if (state.role !== 'owner') chainEl.textContent = 'Audit chain: Owner sign-in required';
    else if (state.chain) {
      chainEl.textContent = `Audit chain: ${state.chain.ok ? 'VERIFIED' : 'CHECK REQUIRED'} (${state.chain.checked ?? state.chain.count ?? 0} entries)`;
    } else chainEl.textContent = 'Audit chain: unavailable';
  }

  if (state.role !== 'owner') {
    list.innerHTML = `<div class="empty-state">Private activity timeline and SHA-256 audit log require Owner sign-in in Settings.</div>`;
    return;
  }

  const deptF = $('tl-filter-dept')?.value || '';
  const agentF = $('tl-filter-agent')?.value || '';
  const missionF = ($('tl-filter-mission')?.value || '').trim().toLowerCase();
  const dateF = $('tl-filter-date')?.value || '';

  const deptMap = new Map(state.agents.map((a) => [a.id, a.department]));
  const filtered = state.events.filter((ev) => {
    const aid = ev.actor || ev.agent_id || '';
    if (deptF && deptMap.get(aid) !== deptF) return false;
    if (agentF && aid !== agentF) return false;
    if (missionF && !JSON.stringify(ev).toLowerCase().includes(missionF)) return false;
    if (dateF && !String(ev.created_at || '').startsWith(dateF)) return false;
    return true;
  });

  if (!filtered.length) {
    list.innerHTML = `<div class="empty-state">No audit events match the active filters.</div>`;
    return;
  }

  const inferEventStatus = (ev) => {
    const raw = String(ev.event_type || ev.action || ev.status || '').toLowerCase();
    if (/fail|error|block|denied|reject/.test(raw)) return 'failed';
    if (/complete|ok|verified|approved|created|pass/.test(raw)) return 'completed';
    if (/pause|pending|wait|queue|retry/.test(raw)) return 'waiting';
    if (/msg|message|handoff|delegat|comm/.test(raw)) return 'communicating';
    if (/start|run|scan|probe|check/.test(raw)) return 'working';
    return 'idle';
  };

  list.innerHTML = filtered
    .slice(0, 60)
    .map((ev) => {
      const actor = ev.actor || ev.agent_id || 'system';
      const action = ev.event_type || ev.action || 'event';
      const msg = ev.summary || ev.message || '';
      const relatedTask = state.tasks.find(t => t.id === ev.task_id);
      const missionId = ev.run_id || ev.mission_id || ev.meta?.run_id || relatedTask?.parent_id || '';
      const st = inferEventStatus(ev);
      const meta = STATUS_META[st] || STATUS_META.idle;
      return `
        <div class="row-item">
          <span class="tl-dot" style="background:${meta.color};" aria-hidden="true"></span>
          <div class="row-top">
            <span class="row-title">${esc(actor)} · ${esc(action)}</span>
            <span class="meta-inline tabular">${esc(fmtTime(ev.created_at))}</span>
          </div>
          <p class="row-body">${esc(msg)}</p>
          <span class="meta-inline">${statusChipHtml(st)}${missionId ? ` · Mission: <span class="tabular">${esc(missionId)}</span>` : ''}</span>
        </div>`;
    })
    .join('');
}

function renderAgentsDirectory() {
  const grid = $('agents-grid');
  const countLbl = $('agents-count-label');
  if (!grid) return;

  const q = state.agentSearch.trim().toLowerCase();
  const filtered = state.agents.filter((a) => {
    if (state.deptFilter && a.department !== state.deptFilter) return false;
    if (!q) return true;
    return (
      a.name.toLowerCase().includes(q) ||
      a.id.toLowerCase().includes(q) ||
      String(a.role || '').toLowerCase().includes(q) ||
      String(a.department || '').toLowerCase().includes(q)
    );
  });

  if (countLbl) {
    countLbl.textContent = `${filtered.length} of ${state.agents.length || "Unavailable"} agents · ${state.departments.length || 5} departments`;
  }

  if (!filtered.length) {
    grid.innerHTML = `<div class="empty-state">No agents match your search or department filter.</div>`;
    return;
  }

  grid.innerHTML = filtered
    .map(
      (a) => `
      <button type="button" class="agent-card" data-agent-id="${esc(a.id)}">
        <div class="row-top" style="width:100%;">
          <span class="row-title">${esc(a.name)}</span>
          ${statusChipHtml(a._status)}
        </div>
        <span class="meta-inline">${esc(a.department)} · ${esc(a.runtime?.enabled === false ? 'Disabled' : 'Enabled')}</span>
        <span class="row-body">${esc(a.role || a.description || '')}</span>
      </button>`
    )
    .join('');

  bindAgentCardTriggers(grid);
}

function openAgentDialog(agentId) {
  const agent = state.agents.find((a) => a.id === agentId);
  if (!agent) return;
  state.selectedAgentId = agentId;
  const dlg = $('agent-dialog');
  if (!dlg) return;

  $('agent-dlg-kicker').textContent = agent.department || 'Agent Details';
  $('agent-dlg-title').textContent = agent.name;

  const myTasks = state.tasks.filter((tk) => tk.assigned_agent === agentId);
  const myMsgs = state.messages
    .filter((m) => m.from_agent === agentId || m.to_agent === agentId)
    .slice(0, 5);
  const collaborators = [
    ...new Set(myMsgs.map((m) => (m.from_agent === agentId ? m.to_agent : m.from_agent))),
  ];
  const failed = myTasks.find((tk) => tk.status === 'failed' || tk.status === 'blocked');
  const activeTask = myTasks.find((tk) => tk.status === 'running') || myTasks[0] || null;
  const completedCount = Number(agent.runtime?.runs_completed || 0);
  const failedCount = Number(agent.runtime?.runs_failed || 0);
  const tools = Array.isArray(agent.allowed_tools) ? agent.allowed_tools.join(', ') : 'Owner sign-in to view';

  const startIso = activeTask?.started_at || activeTask?.created_at || agent.runtime?.last_run_at || '';
  let durationText = 'Not recorded';
  if (activeTask?.started_at) {
    const endMs = activeTask.completed_at ? Date.parse(activeTask.completed_at) : Date.now();
    const diffSec = Math.max(0, Math.round((endMs - Date.parse(activeTask.started_at)) / 1000));
    if (Number.isFinite(diffSec)) durationText = `${diffSec}s (${activeTask.completed_at ? 'completed' : 'elapsed'})`;
  } else if (Number(agent.runtime?.avg_latency_ms || 0) > 0) {
    durationText = `${Math.round(Number(agent.runtime.avg_latency_ms))} ms avg`;
  }
  const attemptsVal = activeTask?.attempts ?? activeTask?.retry_count;
  const completedTasks = myTasks.filter((tk) => tk.status === 'completed');
  const verifiedResults = completedTasks.length
    ? completedTasks
        .slice(0, 3)
        .map((tk) => esc(tk.output_summary || tk.result_summary || tk.title))
        .join('<br>')
    : 'No completed tasks recorded in current session';
  const artifactsVal =
    activeTask?.artifacts?.length
      ? activeTask.artifacts.map((x) => esc(x)).join(', ')
      : activeTask?.output_ref || 'Not recorded';
  const nextPlanned = failed
    ? 'Await diagnosis, fix, or Owner decision.'
    : activeTask?.status === 'running'
      ? 'Finish active task and hand off to Independent Auditor.'
      : activeTask?.status === 'pending' || activeTask?.status === 'queued'
        ? 'Wait for scheduler/worker claim or Chief dependency.'
        : 'Stand by for next Chief instruction.';

  $('agent-dlg-body').innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:0.75rem;margin-bottom:0.65rem;">
      ${statusChipHtml(agent._status)}
      <span class="meta-inline tabular">${completedCount} completed · ${failedCount} failed</span>
    </div>
    <p class="row-body" style="margin-bottom:0.75rem;">${esc(agent.role || agent.description || '')}</p>
    <div class="kv-list">
      <div class="kv-row">
        <div class="kv-key">Assigned Mission / Current Task</div>
        <div class="kv-val">${esc(activeTask ? `${activeTask.title} (${activeTask.status})${activeTask.parent_id ? ` · ${activeTask.parent_id}` : ''}` : 'No active task recorded')}</div>
      </div>
      <div class="kv-row">
        <div class="kv-key">Start Time · Execution Duration</div>
        <div class="kv-val tabular">${esc(startIso ? fmtTime(startIso) : 'Not recorded')} · ${esc(durationText)}</div>
      </div>
      <div class="kv-row">
        <div class="kv-key">Collaborating Agents</div>
        <div class="kv-val">${esc(collaborators.length ? collaborators.join(', ') : 'None recorded in current session')}</div>
      </div>
      <div class="kv-row">
        <div class="kv-key">Tools Being Used / Allowed</div>
        <div class="kv-val">${esc(tools)}</div>
      </div>
      <div class="kv-row">
        <div class="kv-key">Produced Documents / Code</div>
        <div class="kv-val">${artifactsVal}</div>
      </div>
      <div class="kv-row">
        <div class="kv-key">Errors &amp; Recovery Attempts</div>
        <div class="kv-val">${esc(failed ? `${failed.error_message || 'Task blocked/failed'}` : 'No active errors')}${attemptsVal !== undefined ? ` · Attempts: ${esc(attemptsVal)}` : ''}</div>
      </div>
      <div class="kv-row">
        <div class="kv-key">Next Planned Action</div>
        <div class="kv-val">${esc(nextPlanned)}</div>
      </div>
      <div class="kv-row">
        <div class="kv-key">Verified Completed Results</div>
        <div class="kv-val">${verifiedResults}</div>
      </div>
      <div class="kv-row">
        <div class="kv-key">Recent Messages</div>
        <div class="kv-val">${
          myMsgs.length
            ? myMsgs
                .map((m) => `${esc(m.from_agent)} → ${esc(m.to_agent)}: ${esc(String(m.msg_type || m.message_type || 'recorded message').slice(0, 100))}`)
                .join('<br>')
            : state.role === 'owner'
              ? 'No recent messages.'
              : 'Sign in as Owner to view messages.'
        }</div>
      </div>
    </div>
    <div class="btn-row" style="margin-top:0.85rem;">
      <button type="button" class="btn sm secondary" id="dlg-ask-specialist">Ask this specialist</button>
      ${
        state.role === 'owner' && agent.id !== 'chief-supervisor'
          ? `<button type="button" class="btn sm" id="dlg-toggle-agent">${agent.runtime?.enabled === false ? 'Enable Agent' : 'Disable Agent'}</button>`
          : ''
      }
    </div>
  `;

  $('dlg-ask-specialist')?.addEventListener('click', () => {
    dlg.close();
    switchView('home');
    const input = $('chief-input');
    if (input) {
      input.value = `[@${agent.id}] `;
      input.focus();
    }
  });

  $('dlg-toggle-agent')?.addEventListener('click', async () => {
    const nextEnabled = agent.runtime?.enabled === false;
    try {
      await LexAPI.toggleAgent(agent.id, nextEnabled);
      showToast(`${agent.name} ${nextEnabled ? 'enabled' : 'disabled'}.`);
      dlg.close();
      await refreshLiveState();
      renderAgentsDirectory();
    } catch (err) {
      showToast(err.message || 'Could not update agent state.');
    }
  });

  if (typeof dlg.showModal === 'function') dlg.showModal();
  if (state.view === 'live') renderLiveStage();
}

function renderApprovalsPanel() {
  const list = $('approvals-list');
  const count = $('approvals-count');
  if (!list) return;

  const pending = state.approvals.filter((a) => a.status === 'pending');
  if (count) {
    count.textContent =
      state.role === 'owner'
        ? `${pending.length} pending`
        : `${state.overview?.summary?.pending_approvals ?? 0} pending (Owner view)`;
  }

  if (state.role !== 'owner') {
    list.innerHTML = `<div class="empty-state">Sign in as Owner in Settings to inspect and approve proposed code changes, judgments, or policy decisions.</div>`;
    return;
  }

  if (!state.approvals.length) {
    list.innerHTML = `<div class="empty-state">No approval requests in queue.</div>`;
    return;
  }

  list.innerHTML = state.approvals
    .map(
      (a) => `
      <div class="row-item">
        <div class="row-top">
          <span class="row-title">${esc(a.title || a.id)}</span>
          <span class="meta-inline">${esc(a.status)}</span>
        </div>
        <p class="row-body">${esc(a.summary || a.description || '')}</p>
        <span class="meta-inline">Requested by ${esc(a.requested_by || 'agent')} · Risk: ${esc(a.risk_level || 'standard')} · ${esc(fmtTime(a.created_at))}</span>
        ${
          a.status === 'pending'
            ? `<div class="btn-row" style="margin-top:0.35rem;">
                 <button type="button" class="btn sm primary" data-approve="${esc(a.id)}" data-decision="approved">Approve</button>
                 <button type="button" class="btn sm danger" data-approve="${esc(a.id)}" data-decision="rejected">Reject</button>
               </div>`
            : `<span class="meta-inline">Decided: ${esc(a.status)} by ${esc(a.decided_by || 'owner')}</span>`
        }
      </div>`
    )
    .join('');

  list.querySelectorAll('[data-approve]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.approve;
      const decision = btn.dataset.decision;
      try {
        await LexAPI.decideApproval(id, decision);
        showToast(`Approval ${decision}.`);
        await refreshOwnerData();
        renderAll();
      } catch (err) {
        showToast(err.message || 'Approval update failed.');
      }
    });
  });
}

function renderRepoPanel() {
  const prsEl = $('repo-prs-list');
  if (prsEl) {
    if (state.role !== 'owner') {
      prsEl.innerHTML = `<div class="empty-state">Repository PR inspection and security scan require Owner sign-in.</div>`;
    } else {
      const prs = state.repoDiff?.github?.prs || [];
      if (prs.length) {
        prsEl.innerHTML = prs
          .map(
            (pr) => `
            <div class="row-item">
              <div class="row-top">
                <span class="row-title">#${esc(pr.number)} ${esc(pr.title)}</span>
                <span class="meta-inline">${esc(pr.state || 'open')}</span>
              </div>
            </div>`
          )
          .join('');
      } else {
        prsEl.innerHTML = `<div class="empty-state">${esc(state.repoDiff?.diff?.diff || 'No open pull requests fetched in this runtime.')}</div>`;
      }
    }
  }
}

async function loadRepoTree(relPath = '') {
  const treeEl = $('repo-tree-list');
  const pathInput = $('repo-path-input');
  const preview = $('repo-file-preview');
  if (!treeEl) return;
  if (state.role !== 'owner') {
    treeEl.innerHTML = `<div class="empty-state">Owner sign-in required to browse repository files.</div>`;
    return;
  }
  state.currentRepoPath = relPath;
  if (pathInput) pathInput.value = `/${relPath}`;
  if (preview) preview.hidden = true;
  try {
    const res = await LexAPI.repoTree(relPath);
    if (!res.ok) {
      treeEl.innerHTML = `<div class="empty-state">${esc(res.error || 'Directory unavailable.')}</div>`;
      return;
    }
    const entries = res.entries || [];
    if (!entries.length) {
      treeEl.innerHTML = `<div class="empty-state">Directory is empty.</div>`;
      return;
    }
    treeEl.innerHTML = entries
      .map(
        (e) => `
        <button type="button" class="row-item" style="background:transparent;border-left:none;border-right:none;border-top:none;text-align:left;cursor:pointer;" data-repo-type="${esc(e.type)}" data-repo-path="${esc(e.path)}">
          <div class="row-top" style="width:100%;">
            <span class="row-title">${e.type === 'dir' ? '▸ ' : ''}${esc(e.name)}</span>
            <span class="meta-inline tabular">${e.type === 'dir' ? 'folder' : `${e.size} B`}</span>
          </div>
        </button>`
      )
      .join('');
    treeEl.querySelectorAll('[data-repo-path]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tp = btn.dataset.repoType;
        const p = btn.dataset.repoPath;
        if (tp === 'dir') {
          await loadRepoTree(p);
        } else {
          try {
            const f = await LexAPI.repoFile(p);
            if (preview) {
              preview.hidden = false;
              preview.textContent = f.ok ? f.content : f.error || 'Cannot read file.';
            }
          } catch (err) {
            showToast(err.message || 'Unable to load file.');
          }
        }
      });
    });
  } catch (err) {
    treeEl.innerHTML = `<div class="empty-state">${esc(err.message || 'Repository explorer unavailable.')}</div>`;
  }
}

function renderSourcesAndJudgments() {
  const srcEl = $('sources-grid');
  if (srcEl) {
    if (!state.sources.length) {
      srcEl.innerHTML = `<div class="empty-state">No official court sources loaded.</div>`;
    } else {
      srcEl.innerHTML = state.sources
        .map(
          (s) => `
          <div class="row-item">
            <div class="row-top">
              <span class="row-title">${esc(s.name)} (${esc(s.code)})</span>
              <button type="button" class="btn sm" data-probe-code="${esc(s.code)}">Probe</button>
            </div>
            <span class="meta-inline">${esc(s.portal_url || s.url || '')} · Official tier: ${esc(s.authority || 'Primary')}</span>
          </div>`
        )
        .join('');
      srcEl.querySelectorAll('[data-probe-code]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const code = btn.dataset.probeCode;
          btn.disabled = true;
          try {
            const res = await LexAPI.probeSource(code);
            showToast(
              res.reachable
                ? `${code} reachable (HTTP ${res.status_code}, TLS verified).`
                : `${code} unreachable (${res.error || 'check network'}).`
            );
          } catch (err) {
            showToast(err.message || 'Probe requires Owner sign-in.');
          } finally {
            btn.disabled = false;
          }
        });
      });
    }
  }

  const jEl = $('judgments-list');
  if (!jEl) return;
  if (!state.judgments.length) {
    jEl.innerHTML = `<div class="empty-state">No judgment records match your filter.</div>`;
    return;
  }

  const realRecords = state.judgments.filter((j) => !j.is_sample);
  const sampleRecords = state.judgments.filter((j) => j.is_sample);

  const renderRow = (j) => {
    const label = j.is_sample
      ? '<strong style="color:var(--st-waiting);">SAMPLE · FICTIONAL STUDY RECORD</strong>'
      : `<strong style="color:var(--st-completed);">${esc(j.lifecycle_status || 'recorded')}</strong>`;
    const approveBtn =
      state.role === 'owner' && !j.is_sample && j.lifecycle_status === 'verified'
        ? `<button type="button" class="btn sm primary" data-j-approve="${esc(j.id)}">Approve Publication</button>`
        : '';
    return `
      <div class="row-item">
        <div class="row-top">
          <span class="row-title">${esc(j.case_title)}</span>
          <span class="meta-inline">${label}</span>
        </div>
        <span class="meta-inline">${esc(j.citation || 'No citation recorded')} · ${esc(j.court_name || '')} · ${esc(j.decision_date || '')}</span>
        <p class="row-body">${esc(j.summary || '')}</p>
        ${j.statutes?.length ? `<span class="meta-inline">Statutes: ${esc(j.statutes.join(', '))}</span>` : ''}
        ${approveBtn ? `<div class="btn-row" style="margin-top:0.35rem;">${approveBtn}</div>` : ''}
      </div>`;
  };

  jEl.innerHTML =
    `<h3 style="margin-bottom:0.35rem;">Authenticated / Official Records (${realRecords.length})</h3>` +
    (realRecords.length
      ? realRecords.map(renderRow).join('')
      : `<div class="empty-state" style="margin-bottom:0.9rem;">No non-sample verified judgments are published yet.</div>`) +
    `<h3 style="margin:1rem 0 0.35rem;">Preserved Educational SAMPLE Records (${sampleRecords.length})</h3>` +
    (sampleRecords.length
      ? sampleRecords.map(renderRow).join('')
      : `<div class="empty-state">No SAMPLE educational records present.</div>`);

  jEl.querySelectorAll('[data-j-approve]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await LexAPI.transitionJudgment(btn.dataset.jApprove, 'approved_for_publication');
        showToast('Judgment transitioned to approved_for_publication.');
        const res = await safeLoad(() => LexAPI.judgments($('jdg-search-input')?.value || ''), null);
        if (res?.judgments) state.judgments = res.judgments;
        renderSourcesAndJudgments();
        renderKpis();
      } catch (err) {
        showToast(err.message || 'Transition failed.');
      }
    });
  });
}

function renderOpsAccordion() {
  const sEl = $('schedules-list');
  if (sEl) {
    if (state.role !== 'owner') {
      sEl.innerHTML = `<div class="empty-state">Owner sign-in required to view schedules.</div>`;
    } else if (!state.schedules.length) {
      sEl.innerHTML = `<div class="empty-state">No scheduled workflows configured.</div>`;
    } else {
      sEl.innerHTML = state.schedules
        .map(
          (sc) => `
          <div class="row-item">
            <div class="row-top">
              <span class="row-title">${esc(sc.name)}</span>
              <button type="button" class="btn sm" data-run-sched="${esc(sc.id)}">Run Now</button>
            </div>
            <span class="meta-inline">${esc(sc.cron || sc.cadence || '')} · Last: ${esc(sc.last_status || 'never')}</span>
          </div>`
        )
        .join('');
      sEl.querySelectorAll('[data-run-sched]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          try {
            const res = await LexAPI.runSchedule(btn.dataset.runSched);
            showToast(res.summary || `Schedule ${res.status}.`);
            await refreshOwnerData();
            renderOpsAccordion();
          } catch (err) {
            showToast(err.message || 'Could not run schedule.');
          }
        });
      });
    }
  }

  const rEl = $('register-list');
  if (rEl) {
    if (state.role !== 'owner') {
      rEl.innerHTML = `<div class="empty-state">Owner sign-in required to inspect development register.</div>`;
    } else if (!state.registerItems.length) {
      rEl.innerHTML = `<div class="empty-state">No register items recorded.</div>`;
    } else {
      rEl.innerHTML = state.registerItems
        .slice(0, 12)
        .map(
          (item) => `
          <div class="row-item">
            <div class="row-top">
              <span class="row-title">${esc(item.title || item.id)}</span>
              <span class="meta-inline">${esc(item.status || '')}</span>
            </div>
            <span class="meta-inline">${esc(item.owner || '')} · ${esc(item.category || '')}</span>
          </div>`
        )
        .join('');
    }
  }

  const mEl = $('memory-list');
  if (mEl) {
    if (state.role !== 'owner') {
      mEl.innerHTML = `<div class="empty-state">Owner sign-in required to search persistent memory.</div>`;
    } else if (!state.memoryEntries.length) {
      mEl.innerHTML = `<div class="empty-state">No memory entries match your query.</div>`;
    } else {
      mEl.innerHTML = state.memoryEntries
        .slice(0, 20)
        .map(
          (m) => `
          <div class="row-item">
            <div class="row-top">
              <span class="row-title">${esc(m.namespace)} · ${esc(m.mem_key)}</span>
              <span class="meta-inline tabular">v${esc(m.version || 1)}</span>
            </div>
            <p class="row-body">${esc(String(m.content || '').slice(0, 220))}</p>
          </div>`
        )
        .join('');
    }
  }
}

function renderSettingsAuth() {
  const statusEl = $('auth-status-text');
  const isOwner = state.role === 'owner';
  if (statusEl) {
    if (isOwner) {
      statusEl.textContent = `Signed in as Owner (method: ${state.authMethod}). Trusted device (180-day max). Raw owner tokens are never saved in browser storage.`;
    } else if (!state.ownerTokenConfigured) {
      statusEl.textContent =
        'Read-only preview mode. LEXAGENT_OWNER_TOKEN is not configured on this preview server.';
    } else {
      statusEl.textContent = 'Currently in read-only preview mode. Sign in with your Owner token below.';
    }
  }
  $('btn-login').hidden = isOwner;
  $('btn-logout').hidden = !isOwner;
  $('btn-rotate').hidden = !isOwner || state.authMethod !== 'cookie';
  $('btn-logout-all').hidden = !isOwner;
  $('devices-wrap').hidden = !isOwner;
  if (isOwner) loadTrustedDevices();
}

async function loadTrustedDevices() {
  const list = $('devices-list');
  if (!list) return;
  try {
    const res = await LexAPI.listSessions();
    const sessions = res.sessions || [];
    if (!sessions.length) {
      list.innerHTML = `<div class="empty-state">No active device sessions recorded.</div>`;
      return;
    }
    list.innerHTML = sessions
      .map(
        (s) => `
        <div class="row-item">
          <div class="row-top">
            <span class="row-title">${esc(s.device_label || s.id)}${s.is_current ? ' (This device)' : ''}</span>
            <span class="meta-inline">${esc(s.status)}</span>
          </div>
          <span class="meta-inline">${esc(fmtTime(s.created_at))} · Expires ${esc(fmtTime(s.expires_at))}</span>
          ${
            s.status === 'active'
              ? `<div><button type="button" class="btn sm danger" data-revoke-sid="${esc(s.id)}">Revoke</button></div>`
              : ''
          }
        </div>`
      )
      .join('');
    list.querySelectorAll('[data-revoke-sid]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          const out = await LexAPI.revokeSession(btn.dataset.revokeSid);
          showToast('Device session revoked.');
          if (out.revoked_current) {
            setCsrfToken('');
            await bootstrapData();
          } else {
            await loadTrustedDevices();
          }
        } catch (err) {
          showToast(err.message || 'Revoke failed.');
        }
      });
    });
  } catch (err) {
    list.innerHTML = `<div class="empty-state">${esc(err.message || 'Unable to load devices.')}</div>`;
  }
}

function renderResources() {
  const el = $('resources-body');
  if (!el) return;
  const usage = state.modelsPayload?.usage || state.overview?.summary?.usage || {};
  const providers = state.modelsPayload?.providers || state.overview?.models?.providers || [];
  const authoritative = state.modelsPayload?.cloud_budget?.gemini;
  const accounting = authoritative || usage;
  const tokUsed = accounting.total_tokens;
  const tokCap = accounting.daily_token_cap;
  const reqUsed = accounting.calls;
  const reqCap = accounting.daily_request_cap;
  const amount = (used, cap) => Number.isFinite(used) && Number.isFinite(cap) ? `${used.toLocaleString()} / ${cap.toLocaleString()}` : 'Not recorded';
  const actBudget = state.modelsPayload?.cloud_budget?.actions || null;
  const meterBar = (used, cap) => {
    if (!Number.isFinite(used) || !Number.isFinite(cap) || cap <= 0) return '';
    const pct = Math.min(100, Math.max(0, Math.round((used / cap) * 100)));
    const cls = pct >= 90 ? 'usage-fill-danger' : pct >= 70 ? 'usage-fill-warn' : '';
    return `<div class="usage-meter"><div class="progress-track" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><div class="progress-fill ${cls}" style="transform:scaleX(${pct / 100});"></div></div></div>`;
  };
  const rateLimitErrors = state.events.filter((ev) =>
    /429|rate.?limit|quota/i.test(String(ev.event_type || '') + ' ' + String(ev.summary || ''))
  ).length;
  const storageSummary = state.persistence
    ? `${state.persistence.mode || 'unknown'} · Firestore: ${state.persistence.firestore_enabled ? 'enabled' : 'off'}`
    : 'Owner sign-in to inspect';

  el.innerHTML = `
    <div class="kv-list">
      <div class="kv-row">
        <div class="kv-key">Daily Token Limit (configured; not a billing guarantee)</div>
        <div class="kv-val tabular">${amount(tokUsed, tokCap)} tokens</div>
        ${meterBar(tokUsed, tokCap)}
      </div>
      <div class="kv-row">
        <div class="kv-key">Daily Request Cap</div>
        <div class="kv-val tabular">${amount(reqUsed, reqCap)} requests</div>
        ${meterBar(reqUsed, reqCap)}
      </div>
      ${
        actBudget
          ? `<div class="kv-row">
               <div class="kv-key">GitHub Actions Monthly Cap</div>
               <div class="kv-val tabular">${amount(actBudget.estimated_billed_minutes, actBudget.safe_monthly_minute_cap)} min</div>
               ${meterBar(actBudget.estimated_billed_minutes, actBudget.safe_monthly_minute_cap)}
             </div>`
          : ''
      }
      <div class="kv-row">
        <div class="kv-key">Storage · Rate-Limit Events · Billing Risk</div>
        <div class="kv-val">${esc(storageSummary)} · <span class="tabular">${rateLimitErrors}</span> rate-limit event(s) · <strong style="color:var(--st-completed);">${accounting.free_tier_only === true ? 'Free-only policy active' : 'Free-only policy unverified'}</strong></div>
      </div>
    </div>
    ${
      providers.length
        ? `<div class="list-rows" style="margin-top:0.5rem;">
             ${providers
               .map((p) => {
                 const isFree = p.free_tier || p.tier === 'free' || p.tier === 'local_free';
                 const badge = isFree
                   ? '<strong style="color:var(--st-completed);">Free-tier candidate (billing not verified)</strong>'
                   : p.tier === 'paid_blocked'
                     ? '<strong style="color:var(--st-failed);">Blocked (paid)</strong>'
                     : '<strong style="color:var(--st-waiting);">Unverified (off)</strong>';
                 return `
                 <div class="row-item">
                   <div class="row-top">
                     <span class="row-title">${esc(p.name || p.id)}</span>
                     <span class="meta-inline">${badge}</span>
                   </div>
                   <span class="meta-inline">${esc(p.status || '')}${p.notes ? ` · ${esc(p.notes)}` : ''}</span>
                 </div>`;
               })
               .join('')}
           </div>`
        : ''
    }
  `;
}

function renderIntegrations() {
  const el = $('integrations-list');
  if (!el) return;
  if (state.role !== 'owner') {
    el.innerHTML = `<div class="empty-state">Owner sign-in required to inspect live integration probes.</div>`;
    return;
  }
  if (!state.integrations.length) {
    el.innerHTML = `<div class="empty-state">No integrations reported yet. Tap Run Probes.</div>`;
    return;
  }
  el.innerHTML = state.integrations
    .map(
      (i) => `
      <div class="row-item">
        <div class="row-top">
          <span class="row-title">${esc(i.name || i.id)}</span>
          <span class="meta-inline">${esc(i.status || 'unknown')}</span>
        </div>
        <span class="meta-inline">${esc(i.detail || i.message || '')}</span>
      </div>`
    )
    .join('');
}

function renderPersistence() {
  const el = $('persistence-meta');
  if (!el) return;
  if (state.role !== 'owner' || !state.persistence) {
    el.textContent = 'Persistence telemetry visible after Owner sign-in.';
    return;
  }
  const p = state.persistence;
  el.textContent = `Mode: ${p.mode || 'unknown'} · Firestore enabled: ${Boolean(p.firestore_enabled)} · Survives restart: ${Boolean(p.survives_cloud_run_restart)}`;
}

// --- Actions ---
async function handleChiefSubmit(instruction) {
  const text = String(instruction || '').trim();
  if (text.length < 3) return;

  const pii = clientSidePiiCheck(text);
  if (pii.blocked) {
    showToast(`Blocked client-side before sending: detected ${pii.reasons.join(', ')}.`);
    state.chat.push({
      sender: 'chief',
      text: `Security guard stopped this message before leaving your device: detected ${pii.reasons.join(', ')}. Remove confidential client PII before instructing agents.`,
    });
    renderChat();
    return;
  }

  state.chat.push({ sender: 'user', text });
  renderChat();

  if (state.role !== 'owner') {
    state.chat.push({
      sender: 'chief',
      text: 'Preview mode is read-only. Sign in with your Owner token in Settings to dispatch tasks to the 21 agents.',
    });
    renderChat();
    return;
  }

  try {
    const local = $('execution-mode')?.value === 'local';
    const out = local ? await LexAPI.askChief(text) : await LexAPI.dispatchCloud(text);
    if (!local && out.ok === false) throw new Error(out.error || out.status || 'Mission rejected');
    let reply;
    if (!local) {
      if (out.dispatched) {
        reply = `Mission queued and dispatched to GitHub Actions server-side (${out.run_id || 'recorded'}). Follow progress in the Live tab.`;
      } else {
        reply = `Mission queued (${out.run_id || out.id || 'recorded'}). ${out.server_dispatch_configured ? 'Instant launch was not confirmed; waiting for an authorized worker and verified budget.' : 'Server-side GitHub dispatch is not configured yet; queued waiting for an authorized worker (no live AI execution is claimed).'}`;
      }
    } else {
      reply =
        out.summary ||
        out.reply ||
        `Mission completed (${out.run_id || out.status || 'ok'}). Check the Live tab for specialist outputs and auditor verdict.`;
    }
    state.chat.push({ sender: 'chief', text: reply });
    renderChat();
    await refreshOwnerData();
    await refreshLiveState();
    renderAll();
  } catch (err) {
    const input = $('chief-input');
    if (input && !input.value.trim()) input.value = text;
    state.chat.push({ sender: 'chief', text: `Error: ${err.message || 'Request failed.'}` });
    renderChat();
    showToast(err.message || 'Could not dispatch instruction.');
  }
}

async function handleResumeMission(runId, source) {
  if (state.role !== 'owner') {
    showToast('Owner sign-in required.');
    return;
  }
  try {
    if (source === 'github_actions_cloud') {
      await LexAPI.resumeCloudRun(runId);
    } else {
      await LexAPI.resumeRun(runId);
    }
    showToast('Mission resume requested.');
    await refreshLiveState();
  } catch (err) {
    showToast(err.message || 'Unable to resume mission.');
  }
}

async function handleQuickAction(qa) {
  if (qa.action === 'security-scan') {
    switchView('approvals');
    if (state.role !== 'owner') {
      showToast('Sign in as Owner in Settings to run a security scan.');
      return;
    }
    await runSecurityScan();
    return;
  }
  if (qa.action === 'completion-report') {
    const msg = answerActivityQuestion('What work was completed today?', {
      lang: state.lang,
      role: state.role,
      agents: state.agents,
      runs: state.runs,
      tasks: state.tasks,
      approvals: state.approvals,
      judgments: state.judgments,
      events: state.events,
      controlMode: state.controlMode,
    });
    const ans = $('activity-answer');
    if (ans) ans.textContent = msg;
    showToast('Report updated in Ask About Activity.');
    return;
  }
  if (qa.goTab && state.role !== 'owner') {
    switchView(qa.goTab);
    return;
  }
  const input = $('chief-input');
  if (input) input.value = qa.instruction;
  await handleChiefSubmit(qa.instruction);
}

async function runSecurityScan() {
  const out = $('sec-scan-out');
  if (out) out.textContent = 'Scanning workspace files...';
  try {
    const res = await LexAPI.securityScan();
    const c = res.counts_by_severity || {};
    const txt = `Scanned ${res.files_scanned} files · Findings: ${res.findings_count} (critical ${c.critical || 0}, high ${c.high || 0}, medium ${c.medium || 0}, low ${c.low || 0}).`;
    if (out) out.textContent = txt;
    showToast('Security scan complete.');
  } catch (err) {
    if (out) out.textContent = err.message || 'Security scan failed.';
    showToast(err.message || 'Security scan failed.');
  }
}

// --- PWA Registration, Update Detection & Install ---
function isIosSafari() {
  const ua = window.navigator.userAgent || '';
  return /iphone|ipad|ipod/i.test(ua) && /safari/i.test(ua) && !/crios|fxios/i.test(ua);
}

function isStandalone() {
  return (
    window.matchMedia?.('(display-mode: standalone)').matches ||
    window.navigator.standalone === true
  );
}

async function initPwa() {
  const verEl = $('installed-version-label');
  if (verEl) verEl.textContent = `v${APP_VERSION}`;
  const statusEl = $('pwa-status-text');
  const installBtn = $('btn-install-app');

  if (installBtn && !isStandalone()) {
    window.addEventListener('beforeinstallprompt', (ev) => {
      ev.preventDefault();
      state.deferredInstallPrompt = ev;
      installBtn.hidden = false;
    });
    if (isIosSafari()) {
      installBtn.hidden = false;
    }
  }

  if (!('serviceWorker' in navigator)) {
    if (statusEl) statusEl.textContent = 'Service worker unsupported in this browser.';
    return;
  }

  try {
    const reg = await navigator.serviceWorker.register('/sw.js', {updateViaCache: 'none'});
    state.swRegistration = reg;
    if (statusEl) statusEl.textContent = `Service worker active · installed v${APP_VERSION}`;

    const revealUpdate = (worker) => {
      state.swWaiting = worker;
      const banner = $('update-banner');
      if (banner) banner.hidden = false;
      if (statusEl) statusEl.textContent = 'Update downloaded and waiting to apply.';
    };

    if (reg.waiting) revealUpdate(reg.waiting);
    reg.addEventListener('updatefound', () => {
      const installing = reg.installing;
      if (!installing) return;
      installing.addEventListener('statechange', () => {
        if (installing.state === 'installed' && navigator.serviceWorker.controller) {
          revealUpdate(installing);
        }
      });
    });

    let refreshing = false;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (refreshing) return;
      refreshing = true;
      saveUnsentDraft();
      window.location.reload();
    });
  } catch {
    if (statusEl) statusEl.textContent = 'Service worker registration skipped in this context.';
  }

  const remote = await detectRuntimeVersion();
  if (remote?.version && remote.version !== APP_VERSION) {
    const banner = $('update-banner');
    if (banner) banner.hidden = false;
    if (statusEl) {
      statusEl.textContent = `Installed v${APP_VERSION} · Server version v${remote.version} available.`;
    }
  }
}

// --- Voice Input ---
function initVoice() {
  const btn = $('btn-voice');
  if (!btn) return;
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  btn.addEventListener('click', () => {
    if (!SpeechRecognition) {
      showToast('Voice dictation is not supported in this browser. Use keyboard microphone on iPhone.');
      return;
    }
    if (state.listening && state.recognition) {
      state.recognition.stop();
      return;
    }
    const rec = new SpeechRecognition();
    state.recognition = rec;
    rec.lang = state.lang === 'pa' ? 'pa-IN' : state.lang === 'hi' ? 'hi-IN' : 'en-IN';
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onstart = () => {
      state.listening = true;
      btn.textContent = 'Listening...';
      btn.classList.add('primary');
    };
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || '';
      const input = $('chief-input');
      if (input && transcript) {
        input.value = (input.value ? `${input.value} ` : '') + transcript;
        input.focus();
      }
    };
    rec.onerror = () => {
      showToast('Microphone unavailable or permission denied.');
    };
    rec.onend = () => {
      state.listening = false;
      btn.textContent = t('voiceBtn');
      btn.classList.remove('primary');
    };
    rec.start();
  });
}

const LLM_PRESET_NOTES = {
  gemini:
    'Google AI Studio free key: aistudio.google.com (keep billing off). Leave key blank to only update the preferred model.',
  'openai-compat':
    'Free HTTPS presets — Groq: https://api.groq.com/openai/v1 · OpenRouter: https://openrouter.ai/api/v1 · Mistral: https://api.mistral.ai/v1. Tick free-tier verification below.',
  deepseek:
    'DeepSeek API requires paid credit. You can store the key encrypted, and it stays blocked while FREE_TIER_ONLY=true.',
  'local-openai':
    'Use http://localhost:11434/v1 (Ollama) or http://localhost:1234/v1 (LM Studio). Works only on local deployments, not Cloud Run.',
  'muse-ai':
    'Only usable if you have an authorized HTTPS Muse AI endpoint on the allowlist.',
};

function syncLlmSetupFields() {
  const pid = $('llm-provider-select')?.value || 'gemini';
  const prefWrap = $('llm-pref-wrap');
  const urlWrap = $('llm-url-wrap');
  const modelWrap = $('llm-model-wrap');
  const keyWrap = $('llm-key-wrap');
  const freeWrap = $('llm-free-check-wrap');
  const presets = $('llm-presets-note');
  const keyInput = $('llm-api-key');

  if (prefWrap) prefWrap.hidden = pid !== 'gemini';
  if (urlWrap) urlWrap.hidden = pid === 'gemini';
  if (modelWrap) modelWrap.hidden = !['openai-compat', 'local-openai'].includes(pid);
  if (keyWrap) keyWrap.hidden = pid === 'local-openai';
  if (freeWrap) freeWrap.hidden = !['openai-compat', 'muse-ai'].includes(pid);
  if (presets) presets.textContent = LLM_PRESET_NOTES[pid] || '';

  if (keyInput) {
    keyInput.placeholder =
      pid === 'gemini'
        ? 'Paste key from Google AI Studio...'
        : pid === 'deepseek'
          ? 'Paste DeepSeek API key...'
          : 'Paste provider API key...';
  }
  const existing = (state.modelSetup?.providers || []).find((p) => p.id === pid);
  const urlEl = $('llm-base-url');
  const modEl = $('llm-model-id');
  const freeEl = $('llm-free-verified');
  if (urlEl && existing?.base_url) urlEl.value = existing.base_url;
  else if (urlEl && !existing?.base_url && pid === 'local-openai') urlEl.value = 'http://127.0.0.1:11434/v1';
  else if (urlEl) urlEl.value = '';
  if (modEl) modEl.value = existing?.model && existing.model !== 'auto' ? existing.model : '';
  if (freeEl) freeEl.checked = Boolean(existing?.free_verified);
}

function renderModelSetup() {
  const authNote = $('llm-setup-auth-note');
  const form = $('llm-setup-form');
  const list = $('llm-providers-summary');
  const prefSel = $('llm-pref-gemini');
  const isOwner = state.role === 'owner';

  if (form) {
    form.querySelectorAll('input, select, button').forEach((el) => {
      el.disabled = !isOwner;
    });
  }
  if (authNote) {
    if (!isOwner) {
      authNote.textContent =
        'Sign in as Owner in Settings to save encrypted API keys on the server. Raw keys are never saved in your browser.';
    } else if (state.modelSetup) {
      const storeLabel =
        state.modelSetup.storage === 'firestore_encrypted'
          ? 'Encrypted Firestore vault (survives restarts)'
          : 'Encrypted local file (0600)';
      const budLabel = state.modelSetup.budget_authorized_today
        ? 'Free budget authorised today'
        : 'Server inference also needs "Authorise today\'s free budget" in Settings → Advanced';
      authNote.textContent = `${storeLabel} · ${budLabel}.`;
    } else {
      authNote.textContent = 'Encrypted server-side vault ready. Raw keys are never stored in browser storage.';
    }
  }
  if (prefSel && state.modelSetup?.preferred_gemini_model) {
    prefSel.value = state.modelSetup.preferred_gemini_model;
  }
  syncLlmSetupFields();
  if (!list) return;

  const providers = state.modelSetup?.providers || [];
  if (!isOwner || !providers.length) {
    list.innerHTML = '';
    return;
  }
  list.innerHTML = providers
    .map((p) => {
      let badgeCls = 'off';
      let badgeText = 'Not set';
      if (p.status === 'ready') {
        badgeCls = 'ready';
        badgeText = p.source === 'env' ? 'Ready (env)' : 'Ready';
      } else if (p.status === 'blocked_by_zero_budget') {
        badgeCls = 'blocked';
        badgeText = 'Blocked (₹0)';
      } else if (p.status === 'unverified_free_tier') {
        badgeCls = 'warn';
        badgeText = 'Unverified';
      }
      const metaParts = [];
      if (p.key_hint) metaParts.push(p.key_hint);
      if (p.model && p.model !== 'auto') metaParts.push(p.model);
      if (p.source === 'vault') metaParts.push('saved in vault');
      return `
        <div class="llm-provider-row">
          <div class="llm-provider-top">
            <strong>${esc(p.name.split(' (')[0])}</strong>
            <span class="llm-badge ${badgeCls}">${esc(badgeText)}</span>
          </div>
          <span class="meta-inline">${esc(metaParts.join(' · ') || 'No key configured')}</span>
        </div>`;
    })
    .join('');
}

async function refreshModelsAfterSetup() {
  const [modRes, setupRes] = await Promise.all([
    safeLoad(() => LexAPI.models(), state.modelsPayload),
    safeLoad(() => LexAPI.modelSetup(), state.modelSetup),
  ]);
  if (modRes) state.modelsPayload = modRes;
  if (setupRes) state.modelSetup = setupRes;
  renderBanners();
  renderResources();
  renderModelSetup();
  renderKpis();
}

// --- Wire Events ---
function wireEvents() {
  // Slide-out side panel drawer (three-line menu + red/green LLM beacon)
  const sidePanel = $('side-panel');
  const menuBtn = $('btn-side-panel');
  const openSidePanel = ({ openLlmSetup = false } = {}) => {
    if (!sidePanel) return;
    renderBeaconAndDrawer();
    renderModelSetup();
    if (openLlmSetup) {
      const det = $('drawer-llm-setup');
      if (det) det.open = true;
    }
    if (!sidePanel.open && typeof sidePanel.showModal === 'function') {
      sidePanel.showModal();
    } else if (!sidePanel.open) {
      sidePanel.setAttribute('open', '');
    }
    menuBtn?.setAttribute('aria-expanded', 'true');
  };
  const closeSidePanel = () => {
    if (!sidePanel || !sidePanel.open) return;
    const keyInput = $('llm-api-key');
    if (keyInput) keyInput.value = '';
    if (typeof sidePanel.close === 'function') sidePanel.close();
    else sidePanel.removeAttribute('open');
  };
  menuBtn?.addEventListener('click', () => openSidePanel());
  $('llm-beacon')?.addEventListener('click', () => openSidePanel());
  $('btn-open-llm-setup')?.addEventListener('click', () => openSidePanel({ openLlmSetup: true }));
  sidePanel?.addEventListener('close', () => {
    const keyInput = $('llm-api-key');
    if (keyInput) keyInput.value = '';
    menuBtn?.setAttribute('aria-expanded', 'false');
  });
  sidePanel?.addEventListener('click', (ev) => {
    if (ev.target === sidePanel) closeSidePanel();
  });

  // Side-panel AI Model & API Key setup handlers
  $('llm-provider-select')?.addEventListener('change', () => {
    const keyInput = $('llm-api-key');
    if (keyInput) keyInput.value = '';
    const fb = $('llm-setup-feedback');
    if (fb) {
      fb.textContent = '';
      fb.className = 'llm-setup-status';
    }
    syncLlmSetupFields();
  });
  $('llm-setup-form')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    const provider = $('llm-provider-select')?.value || 'gemini';
    const keyEl = $('llm-api-key');
    const fb = $('llm-setup-feedback');
    const payload = {
      provider,
      api_key: (keyEl?.value || '').trim(),
      base_url: ($('llm-base-url')?.value || '').trim(),
      model: ($('llm-model-id')?.value || '').trim(),
      free_verified: ['openai-compat', 'muse-ai'].includes(provider)
        ? Boolean($('llm-free-verified')?.checked)
        : null,
      preferred_gemini_model: provider === 'gemini' ? ($('llm-pref-gemini')?.value || 'auto') : '',
    };
    if (fb) {
      fb.textContent = 'Encrypting & saving on server…';
      fb.className = 'llm-setup-status';
    }
    try {
      const res = await LexAPI.saveModelSetup(payload);
      if (keyEl) keyEl.value = '';
      await refreshModelsAfterSetup();
      const hint = res.saved?.key_hint ? ` (${res.saved.key_hint})` : '';
      if (fb) {
        fb.textContent = `Saved securely on server${hint}. Tap Test to verify connection.`;
        fb.className = 'llm-setup-status ok';
      }
      showToast(`${provider} settings saved securely.`);
    } catch (err) {
      if (keyEl) keyEl.value = '';
      if (fb) {
        fb.textContent = err.message || 'Could not save provider settings.';
        fb.className = 'llm-setup-status err';
      }
      showToast(err.message || 'Save failed.');
    }
  });
  $('btn-llm-test')?.addEventListener('click', async () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    const provider = $('llm-provider-select')?.value || 'gemini';
    const fb = $('llm-setup-feedback');
    if (fb) {
      fb.textContent = `Testing ${provider} (read-only, zero token cost)…`;
      fb.className = 'llm-setup-status';
    }
    try {
      const res = await LexAPI.testModelSetup(provider);
      await refreshModelsAfterSetup();
      if (fb) {
        fb.textContent = res.ok ? (res.message || 'Connected & verified!') : (res.error || res.message || 'Connection test failed.');
        fb.className = `llm-setup-status ${res.ok ? 'ok' : 'err'}`;
      }
      showToast(res.ok ? `${provider} verified!` : `${provider} test failed.`);
    } catch (err) {
      if (fb) {
        fb.textContent = err.message || 'Test request failed.';
        fb.className = 'llm-setup-status err';
      }
      showToast(err.message || 'Test failed.');
    }
  });
  $('btn-llm-delete')?.addEventListener('click', async () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    const provider = $('llm-provider-select')?.value || 'gemini';
    const fb = $('llm-setup-feedback');
    try {
      await LexAPI.deleteModelSetup(provider);
      const keyEl = $('llm-api-key');
      if (keyEl) keyEl.value = '';
      await refreshModelsAfterSetup();
      if (fb) {
        fb.textContent = `Removed saved vault credentials for ${provider}.`;
        fb.className = 'llm-setup-status';
      }
      showToast(`Removed ${provider} key from vault.`);
    } catch (err) {
      if (fb) {
        fb.textContent = err.message || 'Could not remove provider key.';
        fb.className = 'llm-setup-status err';
      }
      showToast(err.message || 'Remove failed.');
    }
  });
  document.querySelectorAll('[data-drawer-view]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const v = btn.dataset.drawerView;
      closeSidePanel();
      if (v) switchView(v);
    });
  });
  $('drawer-btn-refresh')?.addEventListener('click', async () => {
    await refreshLiveState();
    showToast('Status refreshed from live server.');
  });
  $('drawer-btn-updates')?.addEventListener('click', () => {
    closeSidePanel();
    $('btn-check-updates')?.click();
  });
  $('drawer-btn-stop')?.addEventListener('click', () => {
    closeSidePanel();
    $('btn-stop')?.click();
  });

  // Primary nav
  document.querySelectorAll('[data-view], .brand-link').forEach((el) => {
    el.addEventListener('click', (ev) => {
      const v = el.dataset.view || el.dataset.nav;
      if (!v) return;
      ev.preventDefault();
      switchView(v);
    });
  });

  // Chief chat form
  $('chief-form')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const input = $('chief-input');
    const text = input?.value || '';
    if (input) input.value = '';
    await handleChiefSubmit(text);
  });

  // Safe attachment handler: never auto-uploads; PDFs offer explicit owner-confirmed Upload & Verify.
  $('btn-attach')?.addEventListener('click', () => $('attach-file')?.click());
  $('attach-file')?.addEventListener('change', (ev) => {
    const file = ev.target.files?.[0];
    const note = $('attach-note');
    if (!file || !note) return;
    const isPdf = file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf');
    note.hidden = false;
    if (!isPdf) {
      note.textContent = `Selected metadata only: ${file.name} (${Math.round(file.size / 1024)} KB). Raw confidential client files are never uploaded automatically.`;
      const input = $('chief-input');
      if (input && !input.value.includes(file.name)) {
        input.value = `${input.value ? `${input.value}\n` : ''}[Attachment metadata: ${file.name}, ${file.size} bytes]`;
      }
      ev.target.value = '';
      return;
    }
    note.innerHTML = '';
    const info = document.createElement('span');
    info.textContent = `PDF selected: ${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB). Never uploaded without your tap. `;
    note.appendChild(info);
    if (state.role === 'owner') {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn sm primary';
      btn.textContent = 'Upload & Verify PDF';
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        btn.textContent = 'Verifying…';
        try {
          const res = await LexAPI.uploadPdf(file, 'UPLOADED');
          const msg = res.plain_summary || (res.duplicate ? 'Duplicate PDF skipped.' : 'PDF staged as Pending Verification.');
          note.textContent = msg;
          state.chat.push({ sender: 'chief', text: msg });
          renderChat();
          showToast(res.duplicate ? 'Duplicate prevented.' : 'PDF extracted & hashed (unpublished).');
          await refreshOwnerData();
          renderAll();
        } catch (err) {
          note.textContent = `Upload failed: ${err.message || 'Check file and try again.'}`;
          btn.disabled = false;
          btn.textContent = 'Upload & Verify PDF';
          showToast(err.message || 'PDF upload failed.');
        }
      });
      note.appendChild(btn);
    } else {
      const hint = document.createElement('span');
      hint.textContent = 'Sign in as Owner in Settings to upload & verify court PDFs.';
      note.appendChild(hint);
    }
    ev.target.value = '';
  });

  // Mission controls
  $('btn-pause')?.addEventListener('click', async () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    try {
      await LexAPI.setControl('paused', 'Paused from Command Centre');
      state.controlMode = 'paused';
      renderBanners();
      renderMissionSummary();
      renderKpis();
      showToast('System paused.');
    } catch (err) {
      showToast(err.message || 'Pause failed.');
    }
  });
  $('btn-attest')?.addEventListener('click', async () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    const minutes = $('attest-minutes').value;
    if (minutes === '' || !$('attest-billing').checked) return showToast('Enter the minutes used and tick the billing check.');
    try {
      const out = await LexAPI.attestBudget(Number(minutes), true);
      showToast(out.created.length ? `Free budget authorised for ${out.day}.` : `Already authorised for ${out.day}; counters unchanged.`);
      $('attest-billing').checked = false;
    } catch (err) {
      showToast(err.message || 'Could not authorise the budget.');
    }
  });

  $('btn-resume')?.addEventListener('click', async () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    try {
      await LexAPI.setControl('running', 'Resumed from Command Centre');
      state.controlMode = 'running';
      renderBanners();
      renderMissionSummary();
      renderKpis();
      showToast('System resumed.');
    } catch (err) {
      showToast(err.message || 'Resume failed.');
    }
  });
  $('btn-cancel-mission')?.addEventListener('click', async () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    const latest = state.runs[0];
    if (!latest) return showToast('No mission available to cancel.');
    if (latest.source === 'github_actions_cloud') {
      try {
        await LexAPI.cancelCloudRun(latest.id);
        showToast(`Cancellation requested for ${latest.id}.`);
        await refreshLiveState();
      } catch (err) {
        showToast(err.message || 'Unable to cancel cloud mission.');
      }
    } else {
      showToast('Local run already executed or finished. Use Pause/Emergency Stop to halt future work.');
    }
  });
  const stopDlg = $('stop-dialog');
  $('btn-stop')?.addEventListener('click', () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    stopDlg?.showModal();
  });
  stopDlg?.addEventListener('close', async () => {
    if (stopDlg.returnValue !== 'stop') return;
    try {
      await LexAPI.setControl('emergency_stop', 'Owner emergency stop');
      state.controlMode = 'emergency_stop';
      renderBanners();
      renderMissionSummary();
      renderKpis();
      showToast('Emergency Stop activated.');
    } catch (err) {
      showToast(err.message || 'Emergency stop failed.');
    }
  });

  // LexBot companion tap -> grounded plain-language explanation + jump option
  $('lexbot-dock')?.addEventListener('click', () => {
    const bot = computeLexBotState();
    const out = $('activity-answer');
    if (out) {
      out.textContent = `LexBot (${bot.label}): ${bot.detail}`;
    }
    showToast(`LexBot: ${bot.label} — ${bot.detail}`);
  });

  // Ask About Activity
  const runAsk = (q) => {
    const out = $('activity-answer');
    if (!out) return;
    out.textContent = answerActivityQuestion(q, {
      lang: state.lang,
      role: state.role,
      agents: state.agents,
      runs: state.runs,
      tasks: state.tasks,
      approvals: state.approvals,
      judgments: state.judgments,
      events: state.events,
      models: state.modelsPayload,
      repoDiff: state.repoDiff,
      controlMode: state.controlMode,
    });
  };
  $('activity-form')?.addEventListener('submit', (ev) => {
    ev.preventDefault();
    runAsk($('activity-input')?.value || '');
  });
  document.querySelectorAll('.q-chip').forEach((btn) => {
    btn.addEventListener('click', () => runAsk(btn.textContent || ''));
  });

  // Visual mode tabs, Seal/Map layout switch & WCAG 2.2.2 motion toggle
  document.querySelectorAll('.viz-mode-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.dataset.mode || 'network';
      if (next === state.vizMode) return;
      state.vizMode = next;
      runViewTransition(() => renderLiveStage());
    });
  });
  $('btn-network-layout')?.addEventListener('click', () => {
    state.networkLayout = state.networkLayout === 'seal' ? 'map' : 'seal';
    runViewTransition(() => renderLiveStage());
  });
  $('btn-toggle-motion')?.addEventListener('click', () => {
    state.liveMotion = !state.liveMotion;
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (state.liveMotion && reduced) {
      showToast('Device reduced-motion preference is active; keeping visuals calm.');
    }
    renderLiveStage();
  });

  // Timeline filters
  ['tl-filter-dept', 'tl-filter-agent', 'tl-filter-mission', 'tl-filter-date'].forEach((id) => {
    $(id)?.addEventListener('input', renderTimeline);
    $(id)?.addEventListener('change', renderTimeline);
  });

  // Agent directory search
  $('agent-search')?.addEventListener('input', (ev) => {
    state.agentSearch = ev.target.value || '';
    renderAgentsDirectory();
  });

  // Security scan & Repo explorer
  $('btn-sec-scan')?.addEventListener('click', async () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    await runSecurityScan();
  });
  $('btn-repo-up')?.addEventListener('click', async () => {
    const parts = state.currentRepoPath.split('/').filter(Boolean);
    parts.pop();
    await loadRepoTree(parts.join('/'));
  });
  $('repo-details')?.addEventListener('toggle', (ev) => {
    if (ev.target.open && state.role === 'owner') loadRepoTree(state.currentRepoPath);
  });

  // Judgments search & fetch PDF
  $('jdg-search-form')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const q = $('jdg-search-input')?.value || '';
    const res = await safeLoad(() => LexAPI.judgments(q), null);
    if (res?.judgments) {
      state.judgments = res.judgments;
      renderSourcesAndJudgments();
    }
  });
  $('fetch-pdf-form')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const url = ($('pdf-url-input')?.value || '').trim();
    const out = $('fetch-pdf-out');
    if (!url) return;
    if (out) out.textContent = 'Validating URL and fetching...';
    try {
      const res = await LexAPI.fetchPdf(url);
      if (out) out.textContent = `Fetched & hashed: ${res.content_hash || res.sha256 || 'ok'}`;
      showToast('Official PDF verified.');
    } catch (err) {
      if (out) out.textContent = err.message || 'PDF extraction requires Python pypdf worker.';
    }
  });

  // Memory search
  $('mem-search-form')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const q = $('mem-search-input')?.value || '';
    const res = await safeLoad(() => LexAPI.memory(q), { entries: [] });
    state.memoryEntries = res.entries || [];
    renderOpsAccordion();
  });

  // Settings: language & theme
  document.querySelectorAll('.lang-btn').forEach((btn) => {
    btn.addEventListener('click', () => applyLanguage(btn.dataset.lang));
  });
  document.querySelectorAll('.theme-btn').forEach((btn) => {
    btn.addEventListener('click', () => applyTheme(btn.dataset.theme));
  });

  // Auth controls
  $('btn-login')?.addEventListener('click', async () => {
    const token = ($('owner-token-input')?.value || '').trim();
    if (!token) return showToast('Enter your Owner Bearer Token.');
    const remember = Boolean($('remember-device-check')?.checked);
    const label = isIosSafari() ? 'iPhone Safari' : 'Web Browser';
    try {
      const res = await LexAPI.login(token, remember, label);
      $('owner-token-input').value = '';
      if (res.csrf_token) setCsrfToken(res.csrf_token);
      state.role = 'owner';
      state.authMethod = res.auth_method || 'cookie';
      renderSettingsAuth();
      showToast('Signed in securely via HttpOnly cookie.');
      await bootstrapData();
    } catch (err) {
      showToast(err.message || 'Sign-in failed.');
    }
  });
  $('btn-logout')?.addEventListener('click', async () => {
    try {
      await LexAPI.logout();
      state.chat = [];
      setCsrfToken('');
      showToast('Signed out.');
      await bootstrapData();
    } catch (err) {
      showToast(err.message || 'Sign-out failed.');
    }
  });
  $('btn-rotate')?.addEventListener('click', async () => {
    try {
      const res = await LexAPI.rotateSession();
      if (res.csrf_token) setCsrfToken(res.csrf_token);
      showToast('Session token rotated.');
      await loadTrustedDevices();
    } catch (err) {
      showToast(err.message || 'Rotate failed.');
    }
  });
  $('btn-logout-all')?.addEventListener('click', async () => {
    try {
      await LexAPI.logoutAll();
      state.chat = [];
      setCsrfToken('');
      showToast('All trusted devices signed out.');
      await bootstrapData();
    } catch (err) {
      showToast(err.message || 'Could not revoke all devices.');
    }
  });
  $('btn-refresh-devices')?.addEventListener('click', loadTrustedDevices);

  // Integrations check
  $('btn-check-int')?.addEventListener('click', async () => {
    if (state.role !== 'owner') return showToast('Owner sign-in required.');
    try {
      const res = await LexAPI.checkIntegrations();
      state.integrations = res.integrations || [];
      renderIntegrations();
      showToast('Integration probes completed.');
    } catch (err) {
      showToast(err.message || 'Probe failed.');
    }
  });

  // PWA update & install
  $('btn-apply-update')?.addEventListener('click', () => {
    saveUnsentDraft();
    if (state.swWaiting) {
      state.swWaiting.postMessage({ type: 'SKIP_WAITING' });
    } else {
      window.location.reload();
    }
  });
  $('btn-check-updates')?.addEventListener('click', async () => {
    const statusEl = $('pwa-status-text');
    if (statusEl) statusEl.textContent = 'Checking for updates...';
    if (state.swRegistration) {
      try {
        await state.swRegistration.update();
      } catch {}
    }
    const remote = await detectRuntimeVersion();
    if (remote?.version && remote.version !== APP_VERSION) {
      $('update-banner').hidden = false;
      if (statusEl) statusEl.textContent = `New version v${remote.version} available (installed v${APP_VERSION}).`;
      showToast(`Version v${remote.version} is ready.`);
    } else {
      if (statusEl) statusEl.textContent = `Up to date · v${APP_VERSION}`;
      showToast(`You are on the latest version (v${APP_VERSION}).`);
    }
  });
  $('btn-install-app')?.addEventListener('click', async () => {
    if (state.deferredInstallPrompt) {
      state.deferredInstallPrompt.prompt();
      await state.deferredInstallPrompt.userChoice;
      state.deferredInstallPrompt = null;
      $('btn-install-app').hidden = true;
    } else if (isIosSafari()) {
      $('ios-guide-dialog')?.showModal();
    }
  });

  for (const [id,mode,instruction] of [['btn-cloud-discover','discover_models','Discover free-tier models.'],['btn-cloud-test-21','test_all_21','Verify all 21 agents.']]) {
    $(id)?.addEventListener('click', async () => {
      if (state.role !== 'owner') return showToast('Owner sign-in required.');
      if (!window.confirm('Queue this cloud test? A worker and verified budget are required.')) return;
      try { const result = await LexAPI.dispatchCloud(instruction, mode); if(result.ok === false) throw new Error(result.error || result.status); showToast('Queued; waiting for an authorized worker.'); await refreshLiveState(); }
      catch (err) { showToast(err.message || 'Queue failed.'); }
    });
  }

  // Connectivity & tab visibility
  window.addEventListener('online', () => {
    state.online = true;
    bootstrapData();
  });
  window.addEventListener('offline', () => {
    state.online = false;
    annotateAgentStatuses();
    renderBanners();
    syncPolling();
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
      state.swRegistration?.update().catch(() => {});
      refreshLiveState();
    } else syncPolling();
  });
  window.addEventListener('hashchange', () => {
    const hash = window.location.hash.replace('#', '');
    if (['home', 'live', 'agents', 'approvals', 'settings'].includes(hash)) {
      switchView(hash);
    }
  });
}

// --- Boot ---
async function init() {
  const savedLang = safePrefGet('lex_lang', 'en');
  const savedReading = safePrefGet('lex_reading', '0');
  const savedScheme = safePrefGet('lex_color_scheme', 'system');
  applyTheme(savedReading === '1' ? 'reading' : savedScheme);
  applyLanguage(savedLang);

  // Sync CSRF cookie immediately if already present
  const existingCsrf = readCookie('lex_csrf');
  if (existingCsrf) setCsrfToken(existingCsrf);

  wireEvents();
  restoreUnsentDraft();
  initVoice();
  initPwa();
  syncMotionUi();
  window.matchMedia?.('(prefers-reduced-motion: reduce)').addEventListener?.('change', () => {
    syncMotionUi();
    if (state.view === 'live') renderLiveStage();
  });

  const initialHash = window.location.hash.replace('#', '');
  if (['home', 'live', 'agents', 'approvals', 'settings'].includes(initialHash)) {
    switchView(initialHash, { skipTransition: true });
  }

  await bootstrapData();
  syncPolling();
}

init();
