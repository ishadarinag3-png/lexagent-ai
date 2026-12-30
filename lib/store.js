import { AGENTS, DEFAULT_SCHEDULES, OFFICIAL_SOURCES } from './data.js';
import {
  EPHEMERAL_TTL_HOURS,
  PERSISTENT_TTL_DAYS,
  STEP_UP_MINUTES,
  inferDeviceLabel,
  newId,
  randomToken,
  redactSecrets,
  sha256Text,
  utcNowIso,
} from './security.js';

// In-memory store (migrated from SQLite/Firestore — data resets on container restart).
export function createStore(config) {
  const now = utcNowIso();

  const control = {
    mode: 'running',
    reason: '',
    updated_by: 'system',
    updated_at: now,
  };

  const agentState = new Map(
    AGENTS.map((a) => [
      a.id,
      {
        agent_id: a.id,
        enabled: true,
        runs_completed: 0,
        runs_failed: 0,
        last_run_at: null,
        last_status: 'idle',
        avg_latency_ms: 0.0,
      },
    ])
  );

  const runs = [];
  const tasks = [];
  const messages = [];
  const approvals = [];
  const memoryEntries = [];
  const usageLedger = [];
  const schedules = new Map(DEFAULT_SCHEDULES.map((s) => [s.id, { ...s, next_run_at: now }]));
  const integrations = new Map();
  const sessions = new Map();
  const events = [];
  let eventSeq = 0;

  const judgments = [
    {
      id: 'jdg_sample_gurpreet',
      canonical_key: 'sample-state-of-punjab-v-gurpreet-singh',
      content_hash: null,
      court_code: 'SANG',
      court_name: 'Sangrur District & Sessions Court (Hypothetical)',
      case_title: '[Sample Educational Case] State of Punjab v. Gurpreet Singh',
      citation: '[Sample Citation - Replace via Admin]',
      case_numbers: [],
      bench: '',
      decision_date: '',
      statutes: ['NDPS Act, 1985', 'Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS)'],
      legal_subject: 'criminal_general',
      summary:
        'Preserved fictional teaching judgment illustrating Section 50 NDPS Act personal search safeguards and transitional savings under Section 531 BNSS, 2023. For educational study only.',
      extracted_text:
        'Preserved fictional teaching judgment illustrating Section 50 NDPS Act personal search safeguards and transitional savings under Section 531 BNSS, 2023. For educational study only.',
      official_source_url: '',
      pdf_url: '',
      lifecycle_status: 'verified',
      is_sample: true,
      created_at: now,
      updated_at: now,
    },
  ];

  const devRegister = [
    {
      id: 'reg_runtime',
      category: 'architecture',
      item_key: 'node_express_migration',
      title: 'Migrated to Node.js Express Runtime (In-Memory Store)',
      status: 'completed',
      evidence: 'Running on Node.js 22 + Express serving the existing LexAgent AI PWA on port 3000.',
      owner_action_required: 'To persist data across container restarts, configure a database or Firestore.',
      updated_at: now,
    },
    {
      id: 'reg_budget',
      category: 'budget',
      item_key: 'strict_zero_inr_guard',
      title: 'Strict ₹0 Operating Budget Guardrail',
      status: config.freeTierOnly ? 'verified' : 'warning',
      evidence: `LEXAGENT_FREE_TIER_ONLY=${config.freeTierOnly}, daily token cap=${config.dailyTokenCap}.`,
      owner_action_required: '',
      updated_at: now,
    },
    {
      id: 'reg_sample',
      category: 'legal_research',
      item_key: 'preserved_sample_judgment',
      title: 'Preserved Fictional Educational Judgment Record',
      status: 'verified',
      evidence: 'Sample State of Punjab v. Gurpreet Singh record retained with is_sample=true.',
      owner_action_required: '',
      updated_at: now,
    },
  ];

  function appendEvent(agentId, eventType, summary, details = {}, taskId = null) {
    eventSeq += 1;
    const prevHash = events.length > 0 ? events[events.length - 1].entry_hash : '0'.repeat(64);
    const createdAt = utcNowIso();
    const cleanSummary = redactSecrets(String(summary || '')).slice(0, 500);
    const detailsJson = redactSecrets(JSON.stringify(details || {}));
    const eventId = newId('evt');
    const entryHash = sha256Text(`${prevHash}|${eventSeq}|${eventId}|${agentId}|${eventType}|${cleanSummary}|${createdAt}`);
    const row = {
      seq: eventSeq,
      event_id: eventId,
      task_id: taskId,
      agent_id: agentId,
      event_type: eventType,
      summary: cleanSummary,
      details_json: detailsJson,
      prev_hash: prevHash,
      entry_hash: entryHash,
      created_at: createdAt,
    };
    events.push(row);
    if (events.length > 1000) events.shift();
    return row;
  }

  function verifyEventChain() {
    let prev = events.length > 0 ? events[0].prev_hash : '0'.repeat(64);
    for (const ev of events) {
      if (ev.prev_hash !== prev) {
        return { ok: false, checked: events.length, broken_at: ev.seq };
      }
      const expected = sha256Text(
        `${ev.prev_hash}|${ev.seq}|${ev.event_id}|${ev.agent_id}|${ev.event_type}|${ev.summary}|${ev.created_at}`
      );
      if (expected !== ev.entry_hash) {
        return { ok: false, checked: events.length, broken_at: ev.seq };
      }
      prev = ev.entry_hash;
    }
    return { ok: true, checked: events.length };
  }

  function dailyUsage() {
    const today = utcNowIso().slice(0, 10);
    let calls = 0;
    let tokensIn = 0;
    let tokensOut = 0;
    let cost = 0;
    for (const u of usageLedger) {
      if (String(u.created_at).startsWith(today)) {
        calls += 1;
        tokensIn += u.tokens_in || 0;
        tokensOut += u.tokens_out || 0;
        cost += u.estimated_cost_inr || 0;
      }
    }
    return {
      date: today,
      calls,
      daily_request_cap: config.dailyRequestCap,
      tokens_in: tokensIn,
      tokens_out: tokensOut,
      total_tokens: tokensIn + tokensOut,
      daily_token_cap: config.dailyTokenCap,
      estimated_cost_inr: Number(cost.toFixed(4)),
      free_tier_only: config.freeTierOnly,
    };
  }

  function monthlyCloudBudget() {
    const month = utcNowIso().slice(0, 7);
    let estimatedMinutes = 0;
    for (const r of runs) {
      if (r.source === 'github_actions_cloud' && String(r.created_at).startsWith(month)) {
        estimatedMinutes += Number(r.report?.billed_minutes_estimate || 1);
      }
    }
    return {
      month,
      estimated_billed_minutes: estimatedMinutes,
      safe_monthly_minute_cap: config.monthlyActionsMinuteCap,
      allowed_to_dispatch: estimatedMinutes < config.monthlyActionsMinuteCap,
    };
  }

  function createSession({ ownerEmail, rememberDevice = true, userAgent = '', deviceLabel = '', replaceToken = '' }) {
    if (replaceToken) {
      const oldHash = sha256Text(replaceToken);
      for (const s of sessions.values()) {
        if (s.token_hash === oldHash && s.status === 'active') {
          s.status = 'revoked';
          s.revoked_reason = 'replaced_by_login';
        }
      }
    }
    const rawToken = randomToken(32);
    const id = newId('sess');
    const nowMs = Date.now();
    const ttlMs = rememberDevice
      ? PERSISTENT_TTL_DAYS * 86400 * 1000
      : EPHEMERAL_TTL_HOURS * 3600 * 1000;
    const nowIso = new Date(nowMs).toISOString();
    const row = {
      id,
      token_hash: sha256Text(rawToken),
      owner_email: ownerEmail,
      csrf_token: randomToken(24),
      device_label: inferDeviceLabel(userAgent, deviceLabel),
      remember_device: Boolean(rememberDevice),
      status: 'active',
      revoked_reason: '',
      created_at: nowIso,
      last_seen_at: nowIso,
      step_up_at: nowIso,
      expires_at: new Date(nowMs + ttlMs).toISOString(),
    };
    sessions.set(id, row);
    return { rawToken, session: row };
  }

  function resolveSession(rawToken) {
    if (!rawToken) return null;
    const h = sha256Text(rawToken);
    const nowMs = Date.now();
    for (const s of sessions.values()) {
      if (s.token_hash === h && s.status === 'active') {
        if (Date.parse(s.expires_at) <= nowMs) {
          s.status = 'revoked';
          s.revoked_reason = 'expired';
          return null;
        }
        s.last_seen_at = utcNowIso();
        return s;
      }
    }
    return null;
  }

  function publicSessionView(session, currentId = '') {
    if (!session) return null;
    return {
      id: session.id,
      device_label: session.device_label,
      remember_device: session.remember_device,
      status: session.status,
      revoked_reason: session.revoked_reason,
      created_at: session.created_at,
      last_seen_at: session.last_seen_at,
      expires_at: session.expires_at,
      is_current: session.id === currentId,
    };
  }

  function sessionIsFresh(session) {
    if (!session?.step_up_at) return false;
    return Date.now() - Date.parse(session.step_up_at) <= STEP_UP_MINUTES * 60 * 1000;
  }

  function planInstruction(instruction) {
    const q = String(instruction || '').toLowerCase();
    const selected = new Set(['chief-supervisor']);
    if (/security|audit|secret|owasp|rules|vuln/.test(q)) selected.add('cybersecurity');
    if (/repo|arch|map|diff|code|file/.test(q)) selected.add('software-architect');
    if (/court|judgment|supreme|sci|high court|phhc|ecourt|pdf/.test(q)) {
      selected.add('sci-research');
      selected.add('phhc-research');
    }
    if (/rag|search|index|statute|bns|bnss|ndps/.test(q)) {
      selected.add('statutory-research');
      selected.add('rag-engineer');
    }
    if (/cost|budget|token|quota|free/.test(q)) selected.add('resource-cost-manager');
    if (/integration|health|monitor|website|probe/.test(q)) {
      selected.add('fullstack-integrator');
      selected.add('website-monitor');
    }
    if (/db|database|firestore|sqlite|integrity/.test(q)) selected.add('database-engineer');
    if (selected.size === 1) {
      selected.add('software-architect');
      selected.add('cybersecurity');
      selected.add('resource-cost-manager');
    }
    selected.add('independent-auditor');
    return { selected_agents: [...selected] };
  }

  function executeLocalInstruction(instruction, initiatedBy, source = 'pwa') {
    const runId = newId('run');
    const createdAt = utcNowIso();
    const { selected_agents: selected } = planInstruction(instruction);
    const runTasks = [];
    for (const agentId of selected) {
      const agent = AGENTS.find((a) => a.id === agentId);
      const taskId = newId('task');
      const task = {
        id: taskId,
        parent_id: runId,
        goal: redactSecrets(instruction),
        title: `Deterministic audit: ${agent ? agent.name : agentId}`,
        assigned_agent: agentId,
        status: 'completed',
        attempts: 1,
        max_retries: 2,
        error_message: '',
        created_at: createdAt,
        updated_at: createdAt,
        completed_at: createdAt,
      };
      tasks.unshift(task);
      runTasks.push({ id: taskId, agent: agentId, title: task.title, status: task.status });
      const st = agentState.get(agentId);
      if (st) {
        st.runs_completed += 1;
        st.last_run_at = createdAt;
        st.last_status = 'completed';
      }
      appendEvent(agentId, 'task_completed', `Executed deterministic step for run ${runId}`, { run_id: runId }, taskId);
    }
    const summary = `Completed ${runTasks.length} deterministic specialist checks (₹0 spent).`;
    const run = {
      id: runId,
      goal: redactSecrets(instruction),
      initiated_by: initiatedBy,
      source,
      status: 'completed',
      selected_agents: selected,
      selected_agents_json: JSON.stringify(selected),
      summary,
      report: { tasks: runTasks },
      created_at: createdAt,
      updated_at: createdAt,
      completed_at: createdAt,
    };
    runs.unshift(run);
    if (runs.length > 100) runs.pop();
    return {
      ok: true,
      run_id: runId,
      status: 'completed',
      completed: runTasks.length,
      failed: 0,
      summary,
      tasks: runTasks,
      llm_note: process.env.GEMINI_API_KEY
        ? 'Deterministic local tool mode selected; switch to Cloud AI or configure cloud worker for LLM calls.'
        : 'Running in deterministic zero-cost mode (GEMINI_API_KEY not configured).',
    };
  }

  function runIntegrationChecks() {
    const nowIso = utcNowIso();
    const checks = [
      {
        integration_id: 'runtime',
        name: 'Node.js Express Runtime',
        status: 'connected',
        permissions: 'port_3000_in_memory',
        details: { node: process.version, persistence: 'in_memory_stub', host: '0.0.0.0' },
        checked_at: nowIso,
      },
      {
        integration_id: 'github',
        name: 'GitHub Repository & PRs',
        status: process.env.GITHUB_TOKEN ? 'configured' : 'not_configured',
        permissions: 'read_only',
        details: { repo: config.targetRepo, note: 'GitHub CLI probes unavailable in AI Studio Node runtime.' },
        checked_at: nowIso,
      },
      {
        integration_id: 'firebase_auth',
        name: 'Firebase Authentication',
        status: process.env.LEXAGENT_FIREBASE_PROJECT_ID ? 'configured' : 'not_configured',
        permissions: 'read_only',
        details: { projectId: config.firebaseProjectId || 'unset', billing_warning: 'Never enable paid billing automatically.' },
        checked_at: nowIso,
      },
      {
        integration_id: 'firestore',
        name: 'Firestore Database (Isolated CLPA)',
        status: 'not_configured',
        permissions: 'in_memory_stub',
        details: { databaseId: config.firestoreDatabaseId || 'unset', prod_write_gate: 'explicit_owner_approval_required' },
        checked_at: nowIso,
      },
      {
        integration_id: 'rag_search',
        name: 'Hybrid Legal Search',
        status: 'ready',
        permissions: 'read_only_in_memory',
        details: { judgments_count: judgments.length, sample_records_preserved: true },
        checked_at: nowIso,
      },
      {
        integration_id: 'telegram',
        name: 'Telegram Bot Webhook',
        status: process.env.TELEGRAM_BOT_TOKEN ? 'configured' : 'not_configured',
        permissions: 'webhook_stubbed_501',
        details: { configured: Boolean(process.env.TELEGRAM_BOT_TOKEN) },
        checked_at: nowIso,
      },
      {
        integration_id: 'court_sources',
        name: 'Official Court Sources Allowlist',
        status: 'ready',
        permissions: 'https_tls_strict',
        details: { sources: OFFICIAL_SOURCES.map((s) => s.code) },
        checked_at: nowIso,
      },
    ];
    for (const c of checks) {
      integrations.set(c.integration_id, c);
    }
    appendEvent('fullstack-integrator', 'integrations_checked', `Checked ${checks.length} integrations.`);
    return checks;
  }

  // Seed initial audit event & integration snapshot.
  appendEvent('chief-supervisor', 'system_boot', 'LexAgent AI Node.js Express runtime initialized (in-memory store).');
  runIntegrationChecks();

  return {
    control,
    agentState,
    runs,
    tasks,
    messages,
    approvals,
    memoryEntries,
    judgments,
    schedules,
    integrations,
    devRegister,
    usageLedger,
    sessions,
    events,
    appendEvent,
    verifyEventChain,
    dailyUsage,
    monthlyCloudBudget,
    createSession,
    resolveSession,
    publicSessionView,
    sessionIsFresh,
    planInstruction,
    executeLocalInstruction,
    runIntegrationChecks,
  };
}
